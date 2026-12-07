"""Create organization membership, project and versioned BOQ records."""

from alembic import op

revision = "0001_projects_and_boq"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("REVOKE ALL ON SCHEMA constructiq FROM PUBLIC, anon, authenticated")
    op.execute("""
        CREATE TABLE constructiq.organizations (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            name text NOT NULL CHECK (btrim(name) <> ''),
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE constructiq.organization_members (
            organization_id uuid NOT NULL REFERENCES constructiq.organizations(id),
            user_id uuid NOT NULL REFERENCES auth.users(id),
            role text NOT NULL CHECK (role IN ('owner', 'admin', 'qs_editor', 'viewer')),
            PRIMARY KEY (organization_id, user_id)
        )
    """)
    op.execute("CREATE INDEX members_by_user ON constructiq.organization_members(user_id)")
    op.execute("""
        CREATE TABLE constructiq.projects (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            organization_id uuid NOT NULL REFERENCES constructiq.organizations(id),
            name text NOT NULL CHECK (btrim(name) <> ''),
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX projects_by_organization ON constructiq.projects(organization_id)")
    op.execute("""
        CREATE TABLE constructiq.boq_uploads (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            project_id uuid NOT NULL REFERENCES constructiq.projects(id),
            filename text NOT NULL CHECK (btrim(filename) <> ''),
            source_sha256 text NOT NULL CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
            parser_version text NOT NULL,
            column_mapping jsonb NOT NULL CHECK (jsonb_typeof(column_mapping) = 'object'),
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX uploads_by_project ON constructiq.boq_uploads(project_id, created_at)")
    op.execute("""
        CREATE TABLE constructiq.boq_lines (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            upload_id uuid NOT NULL REFERENCES constructiq.boq_uploads(id),
            sheet_name text NOT NULL,
            row_number integer NOT NULL CHECK (row_number > 0),
            original_cells jsonb NOT NULL CHECK (jsonb_typeof(original_cells) = 'object'),
            description text NOT NULL,
            normalized_unit text,
            quantity numeric(18,6) CHECK (quantity >= 0),
            unit_rate numeric(18,6) CHECK (unit_rate >= 0),
            original_amount numeric(18,6) CHECK (original_amount >= 0),
            UNIQUE (upload_id, sheet_name, row_number)
        )
    """)
    for table in ("organizations", "organization_members", "projects", "boq_uploads", "boq_lines"):
        op.execute(f"ALTER TABLE constructiq.{table} ENABLE ROW LEVEL SECURITY")


def downgrade():
    for table in ("boq_lines", "boq_uploads", "projects", "organization_members", "organizations"):
        op.drop_table(table, schema="constructiq")
