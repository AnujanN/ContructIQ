"""Limit project access to the current user's organizations."""

from alembic import op

revision = "0002_project_access"
down_revision = "0001_projects_and_boq"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE ROLE constructiq_api LOGIN NOSUPERUSER NOBYPASSRLS NOINHERIT")
    op.execute("GRANT USAGE ON SCHEMA constructiq TO constructiq_api")
    op.execute("""
        GRANT SELECT ON constructiq.organizations, constructiq.organization_members,
            constructiq.projects TO constructiq_api
    """)
    op.execute("GRANT INSERT (organization_id, name) ON constructiq.projects TO constructiq_api")
    op.execute("""
        CREATE POLICY own_membership ON constructiq.organization_members
        FOR SELECT TO constructiq_api
        USING (user_id = nullif(current_setting('constructiq.user_id', true), '')::uuid)
    """)
    op.execute("""
        CREATE POLICY member_organizations ON constructiq.organizations
        FOR SELECT TO constructiq_api
        USING (id IN (SELECT organization_id FROM constructiq.organization_members))
    """)
    op.execute("""
        CREATE POLICY member_projects ON constructiq.projects
        FOR SELECT TO constructiq_api
        USING (organization_id IN (SELECT organization_id FROM constructiq.organization_members))
    """)
    op.execute("""
        CREATE POLICY editor_projects ON constructiq.projects
        FOR INSERT TO constructiq_api
        WITH CHECK (organization_id IN (
            SELECT organization_id FROM constructiq.organization_members
            WHERE role IN ('owner', 'admin', 'qs_editor')
        ))
    """)
    # Bootstrap the first membership without granting general membership writes.
    op.execute("""
        CREATE FUNCTION constructiq.create_organization(org_name text) RETURNS uuid
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
        DECLARE org_id uuid;
        BEGIN
            INSERT INTO constructiq.organizations(name) VALUES (org_name) RETURNING id INTO org_id;
            INSERT INTO constructiq.organization_members(organization_id, user_id, role)
            VALUES (org_id, nullif(current_setting('constructiq.user_id', true), '')::uuid,
                    'owner');
            RETURN org_id;
        END
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION constructiq.create_organization(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION constructiq.create_organization(text) TO constructiq_api")


def downgrade():
    op.execute("DROP FUNCTION constructiq.create_organization(text)")
    op.execute("DROP POLICY editor_projects ON constructiq.projects")
    op.execute("DROP POLICY member_projects ON constructiq.projects")
    op.execute("DROP POLICY member_organizations ON constructiq.organizations")
    op.execute("DROP POLICY own_membership ON constructiq.organization_members")
    op.execute(
        "REVOKE ALL ON constructiq.organizations, constructiq.organization_members, "
        "constructiq.projects FROM constructiq_api"
    )
    op.execute("REVOKE USAGE ON SCHEMA constructiq FROM constructiq_api")
    op.execute("DROP ROLE constructiq_api")
