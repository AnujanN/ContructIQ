"""Operator-only, local import of bounded reference datasets."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from app.reference_data import PARSER, Source, extract, validate

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "data/raw/references"
LOCAL_DB = "host=127.0.0.1 port=54322 dbname=postgres user=postgres password=postgres"
MAX_SIZE = 32 * 1024 * 1024


def archive(data: bytes, digest: str, directory: Path):
    directory.mkdir(exist_ok=True, parents=True)
    target = directory / digest
    if target.exists():
        if target.read_bytes() != data:
            raise ValueError("Existing archive failed integrity check.")
        return
    temp = target.with_suffix(".part")
    temp.write_bytes(data)
    temp.replace(target)


def fingerprint(accepted):
    # Stable across row order and superficial formatting changes.
    rows = sorted(
        (r["code"], r["description"], r["unit"], str(r["amount"].normalize()), r["page"])
        for r in accepted
    )
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def finish(db, run_id, status, summary, duplicate_of=None):
    db.execute(
        """
        UPDATE constructiq.ingestion_runs
        SET finished_at=clock_timestamp(), status=%s, summary=%s, duplicate_of=%s WHERE id=%s
    """,
        (status, Jsonb(summary), duplicate_of, run_id),
    )
    return {
        "id": str(run_id),
        "status": status,
        **summary,
        "duplicate_of": str(duplicate_of) if duplicate_of else None,
    }


def load_rows(db, run_id, accepted, rejected):
    with db.cursor() as cursor:
        if accepted:
            cursor.executemany(
                """
                INSERT INTO constructiq.rate_observations
                (run_id, code, description, unit, amount, page, source_row, original)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            """,
                [
                    (
                        run_id,
                        r["code"],
                        r["description"],
                        r["unit"],
                        r["amount"],
                        r["page"],
                        r["source_row"],
                        Jsonb(r["original"]),
                    )
                    for r in accepted
                ],
            )
        if rejected:
            cursor.executemany(
                """
                INSERT INTO constructiq.ingestion_rejections
                (run_id,source_row,original,reason) VALUES (%s,%s,%s,%s)
            """,
                [(run_id, r["source_row"], Jsonb(r["original"]), r["reason"]) for r in rejected],
            )


def ingest(path: Path, source: Source, directory: Path = ARCHIVE):
    with path.open("rb") as stream:
        data = stream.read(MAX_SIZE + 1)
    if len(data) > MAX_SIZE:
        raise ValueError("Source exceeds 32 MiB.")
    digest = hashlib.sha256(data).hexdigest()
    meta = source.model_dump(mode="json")
    with psycopg.connect(LOCAL_DB, autocommit=True) as db:
        # One dedicated connection per CLI run. Closing it releases both locks.
        db.execute("SELECT pg_advisory_lock(hashtextextended(%s,1))", (digest,))
        archive(data, digest, directory)
        db.execute("SELECT pg_advisory_lock(hashtextextended(%s,2))", (source.source_key,))
        key = (source.source_key, source.edition)
        db.execute(
            """
            INSERT INTO constructiq.source_documents(source_key, edition, sha256,filename,metadata)
            VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING
        """,
            (*key, digest, path.name, Jsonb(meta)),
        )
        doc, stored = db.execute(
            """
            SELECT id,metadata FROM constructiq.source_documents
            WHERE source_key=%s AND edition=%s AND sha256=%s
        """,
            (*key, digest),
        ).fetchone()
        db.execute(
            """
            UPDATE constructiq.ingestion_runs SET status='failed', finished_at=clock_timestamp(),
            summary='{"error":"Interrupted before completion"}'
            WHERE document_id=%s AND status='running'
        """,
            (doc,),
        )
        run_id = db.execute(
            """
            INSERT INTO constructiq.ingestion_runs(document_id,parser_version,status)
            VALUES (%s,%s,'running') RETURNING id
        """,
            (doc, PARSER),
        ).fetchone()[0]
        try:
            if any(stored[k] != v for k, v in meta.items() if k != "retrieved_at"):
                raise ValueError("Source metadata changed. Use a distinct source key or edition.")
            existing = db.execute(
                """
                SELECT id FROM constructiq.ingestion_runs
                WHERE document_id=%s AND parser_version=%s AND status='completed'
            """,
                (doc, PARSER),
            ).fetchone()
            if existing:
                return finish(
                    db, run_id, "duplicate", {"accepted": 0, "reason": "Same file"}, existing[0]
                )

            rows = extract(data, path.suffix.lower(), source)
            accepted, rejected, summary = validate(rows, source)
            summary["fingerprint"] = fingerprint(accepted)
            if not rejected:
                same = db.execute(
                    """
                    SELECT r.id FROM constructiq.ingestion_runs r
                    JOIN constructiq.source_documents d ON d.id=r.document_id
                    WHERE d.source_key=%s AND d.edition=%s AND r.parser_version=%s
                    AND r.status='completed' AND r.summary->>'fingerprint'=%s
                    AND r.summary->>'rejected'='0'
                    AND (d.metadata - 'retrieved_at')=(%s::jsonb - 'retrieved_at')
                """,
                    (*key, PARSER, summary["fingerprint"], Jsonb(meta)),
                ).fetchone()
                if same:
                    return finish(
                        db,
                        run_id,
                        "duplicate",
                        {"accepted": 0, "reason": "Same normalized rows"},
                        same[0],
                    )
            with db.transaction():
                load_rows(db, run_id, accepted, rejected)
                if not accepted:
                    return finish(db, run_id, "failed", {**summary, "error": "No valid rows"})
                return finish(db, run_id, "completed", summary)
        except Exception as exc:
            message = str(exc) if isinstance(exc, (ValueError, csv.Error)) else type(exc).__name__
            return finish(db, run_id, "failed", {"error": message[:300], "accepted": 0})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--validate", action="store_true", help="Dry run without database writes")
    args = parser.parse_args()
    source = Source.model_validate_json(args.manifest.read_bytes())
    if args.validate:
        if args.file.stat().st_size > MAX_SIZE:
            parser.error("Source exceeds 32 MiB.")
        rows = extract(args.file.read_bytes(), args.file.suffix.lower(), source)
        accepted, rejected, summary = validate(rows, source)
        print(json.dumps({**summary, "rejections": rejected}, indent=2))
        return 0 if accepted and not rejected else 1
    report = ingest(args.file, source)
    print(json.dumps(report, indent=2))
    return int(report["status"] == "failed")


if __name__ == "__main__":
    raise SystemExit(main())
