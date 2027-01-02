"""Database tables. Every schema change also needs an Alembic migration."""

import uuid
from datetime import date, datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint, func, text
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
    # Limits sign-up and "Resend" to one email a minute.
    last_email_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# Fred@x.com and fred@x.com are the same account.
Index("uq_users_email_lower", func.lower(User.email), unique=True)


class TermsAcceptance(Base):
    """Proof of who accepted which version of the Terms, and when. Belongs to a person."""

    __tablename__ = "terms_acceptances"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    terms_version: Mapped[str] = mapped_column(String(20))
    accepted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class EmailToken(Base):
    """A single-use link sent by email. Only the token's hash is stored. Belongs to a person."""

    __tablename__ = "email_tokens"
    # One link of each type per person, so a new one always replaces the old one.
    __table_args__ = (UniqueConstraint("user_id", "type"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # "verify_email" for now; password reset comes later.
    type: Mapped[str] = mapped_column(String(20))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The verify endpoint will use these two (PR 4b in docs/decisions.md).
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    wrong_passwords: Mapped[int] = mapped_column(server_default=text("0"))
