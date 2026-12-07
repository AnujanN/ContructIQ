"""Exercise the migrated local Supabase schema in a rolled-back transaction."""

import os
from uuid import uuid4

import psycopg
import pytest

pytestmark = pytest.mark.skipif(
    os.getenv("TEST_LOCAL_SUPABASE") != "1", reason="requires migrated local Supabase"
)


def test_boq_revisions_and_permissions():
    with psycopg.connect(
        "host=127.0.0.1 port=54322 dbname=postgres user=postgres password=postgres"
    ) as db:
        with db.transaction(force_rollback=True):
            db.execute("SET LOCAL search_path TO constructiq")
            org = db.execute(
                "INSERT INTO organizations(name) VALUES ('Fixture') RETURNING id"
            ).fetchone()[0]
            project = db.execute(
                "INSERT INTO projects(organization_id,name) VALUES (%s,'Fixture') RETURNING id",
                (org,),
            ).fetchone()[0]
            line_sql = """
                INSERT INTO boq_lines(upload_id,sheet_name,row_number,
                                      original_cells,description,quantity)
                VALUES (%s,'Foundation',2,'{}','Concrete',%s)
            """
            for digest, quantity in [("a", 10), ("b", 12)]:
                upload = db.execute(
                    """
                    INSERT INTO boq_uploads(project_id,filename,source_sha256,
                                            parser_version,column_mapping)
                    VALUES (%s,'foundation.xlsx',%s,'v1','{}') RETURNING id
                """,
                    (project, digest * 64),
                ).fetchone()[0]
                db.execute(line_sql, (upload, quantity))
            rows = db.execute(
                """
                SELECT quantity FROM boq_lines JOIN boq_uploads ON boq_uploads.id=upload_id
                WHERE project_id=%s ORDER BY quantity
            """,
                (project,),
            ).fetchall()
            assert rows == [(10,), (12,)]
            with pytest.raises(psycopg.errors.UniqueViolation), db.transaction():
                db.execute(line_sql, (upload, 13))
            with pytest.raises(psycopg.errors.ForeignKeyViolation), db.transaction():
                db.execute(line_sql, (uuid4(), 13))
            for role in ("anon", "authenticated"):
                assert not db.execute(
                    "SELECT has_schema_privilege(%s, 'constructiq', 'USAGE')", (role,)
                ).fetchone()[0]
