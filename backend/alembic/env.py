"""Alembic runs this file for every command (upgrade, downgrade, revision).

It connects Alembic to our app: the database URL comes from app.config
(so from DATABASE_URL), and the list of tables comes from app.helpers.models.
"""

from logging.config import fileConfig

from sqlalchemy import create_engine, pool

from alembic import context
from app.config import settings
from app.helpers.models import Base

config = context.config

# Use the logging settings from alembic.ini.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# The tables Alembic compares against when it autogenerates a migration.
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """'Offline' mode: print the SQL instead of running it (alembic upgrade head --sql)."""
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Normal mode: connect to the database and apply the migrations."""
    engine = create_engine(settings.database_url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
