"""Read-only queries for the local reference library."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.config import get_settings
from app.matching import MatchRequest, Results, rank
from app.projects import project_engine


def library():
    if not get_settings().project_database_url:
        return {"sources": [], "runs": []}
    try:
        with project_engine().connect() as db:
            sources = (
                db.execute(
                    text("""
                SELECT r.id, r.finished_at, r.parser_version, r.summary, d.sha256, d.filename,
                       d.metadata, row_number() OVER (
                           PARTITION BY d.source_key,d.edition ORDER BY r.finished_at DESC
                       ) AS version_rank
                FROM constructiq.ingestion_runs r
                JOIN constructiq.source_documents d ON d.id=r.document_id
                WHERE r.status='completed' ORDER BY r.finished_at DESC
            """)
                )
                .mappings()
                .all()
            )
            runs = (
                db.execute(
                    text("""
                SELECT r.id, r.status, r.summary, r.started_at, d.metadata->>'title' AS title
                FROM constructiq.ingestion_runs r
                JOIN constructiq.source_documents d ON d.id=r.document_id
                ORDER BY r.started_at DESC LIMIT 10
            """)
                )
                .mappings()
                .all()
            )
            return {"sources": [dict(s) for s in sources], "runs": [dict(r) for r in runs]}
    except OperationalError as exc:
        raise HTTPException(503, "Start the local project services to browse references.") from exc


def rates(run_id: UUID):
    try:
        with project_engine().connect() as db:
            rows = (
                db.execute(
                    text("""
                SELECT code,original->>'description' AS description, unit,
                       original->>'unit' AS original_unit, amount::text AS amount, page,
                       d.metadata->>'rate_type' AS rate_type
                FROM constructiq.rate_observations o
                JOIN constructiq.ingestion_runs r ON r.id=o.run_id
                JOIN constructiq.source_documents d ON d.id=r.document_id
                WHERE r.id=:id AND r.status='completed' ORDER BY source_row
            """),
                    {"id": run_id},
                )
                .mappings()
                .all()
            )
            if not rows:
                raise HTTPException(404, "Reference dataset not found.")
            return [dict(r) for r in rows]
    except OperationalError as exc:
        raise HTTPException(503, "Reference library unavailable.") from exc


def match_rates(run_id: UUID, query: MatchRequest) -> Results:
    rows = rates(run_id)
    return rank(query, rows[0]["rate_type"], rows)
