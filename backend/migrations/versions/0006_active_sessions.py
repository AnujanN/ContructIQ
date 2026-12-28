"""Check that the authenticated session still belongs to the caller."""

from alembic import op

revision = "0006_active_sessions"
down_revision = "0005_private_originals"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE FUNCTION constructiq.session_active(uid uuid, sid uuid) RETURNS boolean
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
            SELECT EXISTS (
                SELECT 1 FROM auth.sessions
                WHERE id = sid AND user_id = uid AND (not_after IS NULL OR not_after > now())
            )
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION constructiq.session_active(uuid, uuid) FROM PUBLIC")
    op.execute("""
        GRANT EXECUTE ON FUNCTION constructiq.session_active(uuid, uuid) TO constructiq_api
    """)


def downgrade():
    op.execute("DROP FUNCTION constructiq.session_active(uuid, uuid)")
