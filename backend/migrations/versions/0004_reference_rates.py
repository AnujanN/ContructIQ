"""Separate global source snapshots and ingestion audit records from private BOQs."""

from alembic import op

revision = "0004_reference_rates"
down_revision = "0003_boq_revisions"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE constructiq.source_documents (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            source_key text NOT NULL, edition text NOT NULL,
            sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
            filename text NOT NULL, metadata jsonb NOT NULL,
            registered_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (source_key, edition, sha256)
        )
    """)
    op.execute("""
        CREATE TABLE constructiq.ingestion_runs (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            document_id uuid NOT NULL REFERENCES constructiq.source_documents,
            parser_version text NOT NULL,
            initiated_by text NOT NULL DEFAULT current_user,
            started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            finished_at timestamptz,
            status text NOT NULL CHECK (status IN ('running','completed','failed','duplicate')),
            summary jsonb NOT NULL DEFAULT '{}',
            duplicate_of uuid REFERENCES constructiq.ingestion_runs
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX completed_import ON constructiq.ingestion_runs
        (document_id, parser_version) WHERE status='completed'
    """)
    op.execute("""
        CREATE TABLE constructiq.rate_observations (
            run_id uuid NOT NULL REFERENCES constructiq.ingestion_runs,
            code text NOT NULL, description text NOT NULL, unit text NOT NULL,
            amount numeric(18,6) NOT NULL CHECK (amount > 0),
            page integer NOT NULL CHECK (page > 0), source_row integer NOT NULL,
            original jsonb NOT NULL,
            PRIMARY KEY (run_id, code)
        )
    """)
    op.execute("""
        CREATE TABLE constructiq.ingestion_rejections (
            run_id uuid NOT NULL REFERENCES constructiq.ingestion_runs,
            source_row integer NOT NULL, original jsonb NOT NULL, reason text NOT NULL,
            PRIMARY KEY(run_id, source_row)
        )
    """)
    for table in (
        "source_documents",
        "ingestion_runs",
        "rate_observations",
        "ingestion_rejections",
    ):
        op.execute(f"ALTER TABLE constructiq.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON constructiq.{table} FROM PUBLIC, anon, authenticated")
        if table != "ingestion_rejections":
            op.execute(f"GRANT SELECT ON constructiq.{table} TO constructiq_api")
            op.execute(
                f"CREATE POLICY read_references ON constructiq.{table} "
                "FOR SELECT TO constructiq_api USING (true)"
            )


def downgrade():
    for table in (
        "ingestion_rejections",
        "rate_observations",
        "ingestion_runs",
        "source_documents",
    ):
        op.drop_table(table, schema="constructiq")
