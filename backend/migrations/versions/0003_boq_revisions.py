"""Store immutable, organization-scoped BOQ revisions."""

from alembic import op

revision = "0003_boq_revisions"
down_revision = "0002_project_access"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE constructiq.boq_uploads
            ADD COLUMN revision integer CHECK (revision > 0),
            ADD COLUMN import_key text,
            ADD COLUMN created_by uuid REFERENCES auth.users(id),
            ADD COLUMN summary jsonb,
            ADD UNIQUE (project_id, revision),
            ADD UNIQUE (project_id, import_key)
    """)
    op.execute("""
        ALTER TABLE constructiq.boq_lines
            ADD COLUMN original_unit text,
            ADD COLUMN calculated_amount numeric(26,2),
            ADD COLUMN issues jsonb NOT NULL DEFAULT '[]'
    """)
    op.execute("""
        GRANT SELECT, INSERT ON constructiq.boq_uploads, constructiq.boq_lines
        TO constructiq_api
    """)
    op.execute("""
        CREATE POLICY read_uploads ON constructiq.boq_uploads FOR SELECT TO constructiq_api
        USING (project_id IN (SELECT id FROM constructiq.projects))
    """)
    op.execute("""
        CREATE POLICY write_uploads ON constructiq.boq_uploads FOR INSERT TO constructiq_api
        WITH CHECK (
            created_by = nullif(current_setting('constructiq.user_id', true), '')::uuid
            AND revision IS NOT NULL AND import_key IS NOT NULL AND summary IS NOT NULL
            AND project_id IN (
                SELECT p.id FROM constructiq.projects p
                JOIN constructiq.organization_members m USING (organization_id)
                WHERE m.role IN ('owner', 'admin', 'qs_editor')
            )
        )
    """)
    op.execute("""
        CREATE POLICY read_lines ON constructiq.boq_lines FOR SELECT TO constructiq_api
        USING (upload_id IN (SELECT id FROM constructiq.boq_uploads))
    """)
    op.execute("""
        CREATE POLICY write_lines ON constructiq.boq_lines FOR INSERT TO constructiq_api
        WITH CHECK (upload_id IN (
            SELECT u.id FROM constructiq.boq_uploads u
            JOIN constructiq.projects p ON p.id = u.project_id
            JOIN constructiq.organization_members m USING (organization_id)
            WHERE m.role IN ('owner', 'admin', 'qs_editor')
            AND u.created_by = nullif(current_setting('constructiq.user_id', true), '')::uuid
        ))
    """)


def downgrade():
    op.execute("DROP POLICY write_lines ON constructiq.boq_lines")
    op.execute("DROP POLICY read_lines ON constructiq.boq_lines")
    op.execute("DROP POLICY write_uploads ON constructiq.boq_uploads")
    op.execute("DROP POLICY read_uploads ON constructiq.boq_uploads")
    op.execute("""
        REVOKE SELECT, INSERT ON constructiq.boq_uploads, constructiq.boq_lines
        FROM constructiq_api
    """)
    op.execute("""
        ALTER TABLE constructiq.boq_lines DROP COLUMN original_unit,
            DROP COLUMN calculated_amount, DROP COLUMN issues
    """)
    op.execute("""
        ALTER TABLE constructiq.boq_uploads DROP COLUMN revision, DROP COLUMN import_key,
            DROP COLUMN created_by, DROP COLUMN summary
    """)
