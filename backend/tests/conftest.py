"""Points all tests at a separate officetalk_test database, never the dev one."""

import os
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, delete, make_url, text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.database import TEST_DATABASE, require_test_database, to_test_url

# Runs before any test module imports the app, so app.db only ever sees the test database.
# server_url is kept only to create the test database: you can't do that from inside it.
server_url = make_url(os.environ["DATABASE_URL"])
os.environ["DATABASE_URL"] = to_test_url(os.environ["DATABASE_URL"]).render_as_string(
    hide_password=False
)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="session")
def alembic_config() -> Config:
    """A freshly created test database, migrated to the latest version.

    Every test that uses the database must depend on this, directly or through `session`.
    """
    from app.db import DATABASE_URL

    # Created here, not by a Postgres init script: those only run on an empty volume.
    admin = create_engine(server_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f"DROP DATABASE IF EXISTS {TEST_DATABASE} WITH (FORCE)"))
        connection.execute(text(f"CREATE DATABASE {TEST_DATABASE}"))
    admin.dispose()

    # The address the app, migrations and cleanup all use. Checked before any of them run.
    require_test_database(DATABASE_URL)

    config = Config(Path(__file__).parents[1] / "alembic.ini")
    command.upgrade(config, "head")
    return config


@pytest.fixture
async def session(alembic_config: Config) -> AsyncIterator[AsyncSession]:
    from app.db import SessionLocal, engine
    from app.models import User

    async with SessionLocal() as session:
        yield session
        await session.rollback()
        await session.execute(delete(User))
        await session.commit()
    # Each test has its own event loop, and pooled connections can't move between loops.
    await engine.dispose()


@pytest.fixture
def outbox() -> list:
    """Every email sent through `client`, oldest first."""
    return []


@pytest.fixture
async def client(session: AsyncSession, outbox: list) -> AsyncIterator[httpx.AsyncClient]:
    """Calls the app directly. Emails go to `outbox`, and no password counts as breached."""
    from app.auth import get_http_client
    from app.mailer import Email, Mailer, get_mailer
    from app.main import app

    class FakeMailer(Mailer):
        async def send(self, email: Email) -> None:
            outbox.append(email)

    async def fake_breach_client() -> AsyncIterator[httpx.AsyncClient]:
        no_breaches = httpx.MockTransport(lambda request: httpx.Response(200))
        async with httpx.AsyncClient(transport=no_breaches) as fake:
            yield fake

    app.dependency_overrides[get_http_client] = fake_breach_client
    app.dependency_overrides[get_mailer] = FakeMailer
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()
