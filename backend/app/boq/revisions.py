"""Confirm a validated BOQ and read immutable snapshots by project."""

import hashlib
import json
from datetime import datetime
from decimal import Decimal
from itertools import batched
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import Connection, text
from sqlalchemy.exc import DataError, IntegrityError

from app.auth import CurrentUser
from app.boq.parser import MAX_BYTES, BoqError, make_preview, parse_mapping, read_table
from app.boq.schemas import Preview
from app.projects import Database, membership, open_project
from app.storage import StorageError, local_storage

router = APIRouter(prefix="/api/v1", tags=["BOQ revisions"])
BATCH_SIZE = 100
DataKind = Literal["synthetic_demo", "user_supplied_unverified"]


class Revision(BaseModel):
    id: UUID
    project_id: UUID
    revision: int
    filename: str
    created_at: datetime
    sheet: str
    total_rows: int
    review_rows: int
    calculated_subtotal: Decimal
    complete_pricing: bool
    data_kind: DataKind
    original_available: bool = False


class SavedPreview(Preview):
    id: UUID
    project_id: UUID
    revision: int
    header_row: int
    data_kind: DataKind


REVISION_FIELDS = """
    id, project_id, revision, filename, created_at, summary->>'sheet' AS sheet,
    summary->>'total_rows' AS total_rows, summary->>'review_rows' AS review_rows,
    summary->>'calculated_subtotal' AS calculated_subtotal,
    summary->>'complete_pricing' AS complete_pricing, summary->>'data_kind' AS data_kind
"""

# PostgreSQL expands one bound JSON array per batch. Decimal values travel as strings.
INSERT_LINES = text("""
    INSERT INTO constructiq.boq_lines (
        upload_id, sheet_name, row_number, original_cells, description, original_unit,
        normalized_unit, quantity, unit_rate, original_amount, calculated_amount, issues
    )
    SELECT :upload_id, :sheet, row_number, original, description, original_unit,
           normalized_unit, quantity, unit_rate, original_amount, calculated_amount, issues
    FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS lines(
        row_number integer, original jsonb, description text, original_unit text,
        normalized_unit text, quantity numeric, unit_rate numeric, original_amount numeric,
        calculated_amount numeric, issues jsonb
    )
""")


def insert_lines(db: Connection, upload_id: UUID, preview: Preview) -> None:
    for batch in batched(preview.lines, BATCH_SIZE):
        rows = [line.model_dump(mode="json") for line in batch]
        db.execute(
            INSERT_LINES,
            {
                "upload_id": upload_id,
                "sheet": preview.sheet,
                "rows": json.dumps(rows),
            },
        )


def import_key(preview: Preview, header_row: int, data_kind: DataKind) -> str:
    fields = [
        preview.sha256,
        preview.sheet,
        header_row,
        preview.mapping.model_dump(),
        preview.parser_version,
        preview.formula_version,
        data_kind,
    ]
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


def retain_original(db: Connection, project: UUID, digest: str, data: bytes):
    key = db.scalar(
        text("""
        INSERT INTO constructiq.project_originals(project_id, sha256)
        VALUES (:project, :digest) ON CONFLICT DO NOTHING
        RETURNING bucket || '/' || object_key
    """),
        {"project": project, "digest": digest},
    )
    if key:
        try:
            local_storage().put(key, data)
        except StorageError as exc:
            raise HTTPException(503, "Could not save the original. Check local storage.") from exc


@router.post("/projects/{project_id}/boq-uploads", status_code=201)
def save_revision(
    project_id: UUID,
    db: Database,
    user: CurrentUser,
    response: Response,
    file: Annotated[UploadFile, File()],
    mapping: Annotated[str, Form()],
    sheet: Annotated[str, Form()],
    header_row: Annotated[int, Form(ge=1, le=20)] = 1,
    data_kind: Annotated[DataKind, Form()] = "user_supplied_unverified",
) -> Revision:
    project = open_project(project_id, db)
    if membership(db, project.organization_id).role == "viewer":
        raise HTTPException(403, "Viewers cannot save BOQ revisions.")
    columns = parse_mapping(mapping)
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Choose a file no larger than 2 MiB.")
    table = read_table(data, file.filename or "upload", sheet, header_row)
    preview = make_preview(table, columns)
    if preview.error_rows:
        invalid = [
            str(line.row_number)
            for line in preview.lines
            if any(issue.severity == "error" for issue in line.issues)
        ]
        numbers = ", ".join(invalid[:8]) + ("…" if len(invalid) > 8 else "")
        raise BoqError(f"Fix validation errors in source row(s) {numbers} before saving.")

    # Serialize revision numbering and retries only within this project.
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": str(project_id)}
    )
    params = {"project": project_id, "key": import_key(preview, header_row, data_kind)}
    existing = (
        db.execute(
            text(f"""
        SELECT {REVISION_FIELDS} FROM constructiq.boq_uploads
        WHERE project_id = :project AND import_key = :key
    """),
            params,
        )
        .mappings()
        .one_or_none()
    )
    if existing:
        retain_original(db, project_id, preview.sha256, data)
        response.status_code = 200
        return Revision(**existing, original_available=True)

    summary = preview.model_dump(
        mode="json",
        exclude={"lines", "filename", "sha256", "mapping", "parser_version", "persisted"},
    )
    summary.update(header_row=header_row, data_kind=data_kind, headers=table.inspection.headers)
    try:
        row = (
            db.execute(
                text(f"""
            INSERT INTO constructiq.boq_uploads(
                project_id, revision, import_key, created_by, filename,
                source_sha256, parser_version, column_mapping, summary
            )
            SELECT :project, coalesce(max(revision), 0) + 1, :key, :uid, :filename,
                   :digest, :parser, CAST(:mapping AS jsonb), CAST(:summary AS jsonb)
            FROM constructiq.boq_uploads WHERE project_id = :project
            RETURNING {REVISION_FIELDS}
        """),
                {
                    **params,
                    "uid": user.id,
                    "filename": preview.filename,
                    "digest": preview.sha256,
                    "parser": preview.parser_version,
                    "mapping": columns.model_dump_json(),
                    "summary": json.dumps(summary),
                },
            )
            .mappings()
            .one()
        )
        revision = Revision(**row, original_available=True)
        insert_lines(db, revision.id, preview)
        retain_original(db, project_id, preview.sha256, data)
    except (IntegrityError, DataError) as exc:
        # Propagate out of the request transaction so all earlier batches roll back.
        raise HTTPException(409, "Could not store the full BOQ. No revision was saved.") from exc
    return revision


@router.get("/projects/{project_id}/boq-uploads")
def history(project_id: UUID, db: Database) -> list[Revision]:
    open_project(project_id, db)
    rows = db.execute(
        text(f"""
        SELECT {REVISION_FIELDS}, EXISTS (
            SELECT 1 FROM constructiq.project_originals o
            WHERE o.project_id = u.project_id AND o.sha256 = u.source_sha256
        ) AS original_available FROM constructiq.boq_uploads u
        WHERE project_id = :project AND revision IS NOT NULL ORDER BY revision DESC
    """),
        {"project": project_id},
    ).mappings()
    return [Revision.model_validate(row) for row in rows]


@router.get("/boq-uploads/{upload_id}/original")
def download_original(upload_id: UUID, db: Database) -> Response:
    # Both sides are filtered by project membership before the service key is used.
    row = (
        db.execute(
            text("""
        SELECT o.bucket, o.object_key, o.sha256 FROM constructiq.boq_uploads u
        JOIN constructiq.project_originals o
          ON o.project_id = u.project_id AND o.sha256 = u.source_sha256
        WHERE u.id = :id AND u.revision IS NOT NULL
    """),
            {"id": upload_id},
        )
        .mappings()
        .one_or_none()
    )
    if not row:
        raise HTTPException(404, "Original file not found.")
    try:
        data = local_storage().download(f"{row['bucket']}/{row['object_key']}", row["sha256"])
    except StorageError as exc:
        raise HTTPException(503, "Could not retrieve and verify the original.") from exc
    return Response(
        data, media_type="application/octet-stream", headers={"Content-Disposition": "attachment"}
    )


@router.get("/boq-uploads/{upload_id}/preview")
def read_revision(upload_id: UUID, db: Database) -> SavedPreview:
    upload = (
        db.execute(
            text("""
        SELECT id, project_id, revision, filename, source_sha256 AS sha256,
               parser_version, column_mapping AS mapping, summary
        FROM constructiq.boq_uploads WHERE id = :id AND revision IS NOT NULL
    """),
            {"id": upload_id},
        )
        .mappings()
        .one_or_none()
    )
    if upload is None:
        raise HTTPException(404, "BOQ revision not found.")
    rows = db.execute(
        text("""
        SELECT row_number, original_cells, description, original_unit, normalized_unit,
               trim_scale(quantity) AS quantity, trim_scale(unit_rate) AS unit_rate,
               trim_scale(original_amount) AS original_amount, calculated_amount, issues
        FROM constructiq.boq_lines WHERE upload_id = :id ORDER BY row_number
    """),
        {"id": upload_id},
    ).mappings()
    summary = upload["summary"]
    lines = [
        {**row, "original": {h: row["original_cells"][h] for h in summary["headers"]}}
        for row in rows
    ]
    if len(lines) != summary["total_rows"]:
        raise HTTPException(409, "Stored row count does not match the BOQ summary.")
    return SavedPreview.model_validate({**upload, **summary, "lines": lines, "persisted": True})
