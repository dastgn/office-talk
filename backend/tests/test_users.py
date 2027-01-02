import uuid
from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User

pytestmark = pytest.mark.anyio


def make_user(email: str) -> User:
    return User(email=email, name="Fred", date_of_birth=date(2000, 1, 31), country="GB")


async def test_new_user_gets_uuid_and_timestamps(session: AsyncSession) -> None:
    user = make_user("fred@example.com")
    session.add(user)
    await session.commit()

    assert isinstance(user.id, uuid.UUID)
    assert user.created_at.tzinfo is not None
    assert user.updated_at == user.created_at
    assert user.email_verified_at is None
    assert user.password_hash is None


async def test_updated_at_moves_on_change(session: AsyncSession) -> None:
    user = make_user("fred@example.com")
    session.add(user)
    await session.commit()
    created_at = user.created_at

    user.name = "Freddie"
    await session.commit()

    assert user.updated_at > created_at
    assert user.created_at == created_at


async def test_email_is_unique_ignoring_capitals(session: AsyncSession) -> None:
    session.add(make_user("fred@example.com"))
    await session.commit()

    session.add(make_user("Fred@Example.com"))
    with pytest.raises(IntegrityError, match="uq_users_email_lower"):
        await session.commit()
