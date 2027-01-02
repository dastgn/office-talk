"""Alembic entry point: runs migrations against the database in DATABASE_URL."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from app import models  # noqa: F401  (registers the tables on Base.metadata)
from app.db import DATABASE_URL, Base

if context.config.config_file_name:
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)

if context.is_offline_mode():
    raise SystemExit("Offline mode (--sql) isn't set up; run migrations against a database.")

# Migrations run one at a time, so a plain sync connection is enough. psycopg does both.
with create_engine(DATABASE_URL, poolclass=pool.NullPool).connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
