"""Database tables. Every schema change also needs an Alembic migration."""

from datetime import date, datetime

from sqlalchemy import DateTime, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class User(Base):
    """A person. Has no company_id because one user can belong to several companies."""

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(254))
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    name: Mapped[str] = mapped_column(String(100))
    # Empty for people who only sign in with Google or Microsoft.
    password_hash: Mapped[str | None] = mapped_column(String(255))
    date_of_birth: Mapped[date]
    # Two-letter ISO 3166-1 code, such as GB or US.
    country: Mapped[str] = mapped_column(String(2))


# Fred@x.com and fred@x.com are the same account.
Index("uq_users_email_lower", func.lower(User.email), unique=True)
