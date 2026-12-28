"""Track immutable project originals separately from reference archives."""

from alembic import op

revision = "0005_private_originals"
down_revision = "0004_reference_rates"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE constructiq.project_originals (
            project_id uuid NOT NULL REFERENCES constructiq.projects(id),
            sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
            bucket text NOT NULL DEFAULT 'constructiq-user-uploads'
                CHECK (bucket = 'constructiq-user-uploads'),
            object_key text GENERATED ALWAYS AS (project_id::text || '/' || sha256) STORED,
            PRIMARY KEY(project_id, sha256)
        )
    """)
    op.execute("ALTER TABLE constructiq.project_originals ENABLE ROW LEVEL SECURITY")
    op.execute("GRANT SELECT, INSERT ON constructiq.project_originals TO constructiq_api")
    op.execute("""
        CREATE POLICY read_originals ON constructiq.project_originals
        FOR SELECT TO constructiq_api
        USING (project_id IN (SELECT id FROM constructiq.projects))
    """)
    op.execute("""
        CREATE POLICY store_originals ON constructiq.project_originals
        FOR INSERT TO constructiq_api WITH CHECK (
            project_id IN (
                SELECT p.id FROM constructiq.projects p
                JOIN constructiq.organization_members m USING (organization_id)
                WHERE m.role IN ('owner', 'admin', 'qs_editor')
            )
        )
    """)
    op.execute("""
        ALTER TABLE constructiq.source_documents
        ADD COLUMN storage_bucket text CHECK (storage_bucket = 'constructiq-source-documents'),
        ADD COLUMN object_key text GENERATED ALWAYS AS
            (CASE WHEN storage_bucket IS NOT NULL THEN sha256 END) STORED
    """)


def downgrade():
    op.execute("""
        ALTER TABLE constructiq.source_documents DROP COLUMN object_key, DROP COLUMN storage_bucket
    """)
    op.execute("DROP TABLE constructiq.project_originals")
