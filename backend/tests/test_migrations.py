import os

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def table_names() -> set[str]:
    engine = create_engine(os.environ["DATABASE_URL"])
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_migrations_undo_and_reapply(alembic_config: Config) -> None:
    assert "users" in table_names()

    command.downgrade(alembic_config, "base")
    assert "users" not in table_names()

    command.upgrade(alembic_config, "head")
    assert "users" in table_names()


def test_models_match_migrations(alembic_config: Config) -> None:
    # Raises if a model changed without a migration.
    command.check(alembic_config)
