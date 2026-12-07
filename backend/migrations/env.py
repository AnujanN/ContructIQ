import os

from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

# Local Supabase CLI defaults. Only migration commands use this identity.
url = make_url(
    os.environ.get(
        "LOCAL_MIGRATION_URL", "postgresql+psycopg://postgres:postgres@127.0.0.1:54322/postgres"
    )
)
if url.drivername != "postgresql+psycopg" or url.host not in {"127.0.0.1", "localhost", "::1"}:
    raise ValueError("Local migrations require PostgreSQL on loopback.")

if context.is_offline_mode():
    context.configure(url=url, version_table_schema="constructiq", literal_binds=True)
    with context.begin_transaction():
        context.execute("CREATE SCHEMA IF NOT EXISTS constructiq")
        context.run_migrations()
else:
    with create_engine(url, poolclass=NullPool).begin() as connection:
        connection.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS constructiq")
        context.configure(connection=connection, version_table_schema="constructiq")
        context.run_migrations()
