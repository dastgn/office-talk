"""Account endpoints. Sign-up is public, so it has no permission check."""

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends
from fastapi.exceptions import RequestValidationError
from pydantic import AfterValidator, BaseModel, SecretStr, StringConstraints
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.age import is_old_enough, minimum_age
from app.db import get_session
from app.models import TermsAcceptance, User
from app.passwords import PasswordError, check_new_password, hash_password

# The Terms and Privacy pages people accept at sign-up. Change this whenever their text changes.
TERMS_VERSION = "draft-1"

# Plain addresses only. Everything this allows, Mailer can send to.
_ATOM = r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
EMAIL_PATTERN = rf"^{_ATOM}(?:\.{_ATOM})*@{_LABEL}(?:\.{_LABEL})+$"

router = APIRouter(prefix="/auth", tags=["auth"])


def known_country(country: str) -> str:
    minimum_age(country)  # Raises ValueError for an unknown code.
    return country


class SignUp(BaseModel):
    email: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=254, pattern=EMAIL_PATTERN)
    ]
    # No control characters: Postgres can't store some of them.
    name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=100, pattern=r"^\P{Cc}+$"
        ),
    ]
    # SecretStr prints as stars, so the password can't end up in a log by accident.
    password: SecretStr
    date_of_birth: date
    country: Annotated[str, AfterValidator(known_country)]
    accept_terms: Literal[True]


class SignUpReply(BaseModel):
    status: Literal["check_your_email"] = "check_your_email"


async def get_http_client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient() as client:
        yield client


def field_error(field: str, message: str) -> RequestValidationError:
    """Same shape as FastAPI's own errors, so the form can show every error the same way."""
    return RequestValidationError([{"loc": ("body", field), "msg": message, "type": "value_error"}])


@router.post("/sign-up", status_code=202)
async def sign_up(
    details: SignUp,
    session: Annotated[AsyncSession, Depends(get_session)],
    http_client: Annotated[httpx.AsyncClient, Depends(get_http_client)],
) -> SignUpReply:
    """Creates an unverified account.

    The reply never says whether the email already has an account. Every check and the slow
    password hash happen before we look, so errors don't give it away and response times differ
    only by the few moments it takes to save.
    """
    if not is_old_enough(details.date_of_birth, details.country, datetime.now(UTC).date()):
        age = minimum_age(details.country)
        raise field_error("date_of_birth", f"You must be at least {age} to sign up.")

    password = details.password.get_secret_value()
    try:
        await check_new_password(password, http_client)
    except PasswordError as error:
        raise field_error("password", str(error)) from None
    password_hash = await hash_password(password)

    # One statement, so two sign-ups at the same moment can't both create the account.
    user_id = await session.scalar(
        insert(User)
        .values(
            email=details.email,
            name=details.name,
            password_hash=password_hash,
            date_of_birth=details.date_of_birth,
            country=details.country,
        )
        .on_conflict_do_nothing(index_elements=[func.lower(User.email)])
        .returning(User.id)
    )
    # No id means the email is taken. That account stays exactly as it was.
    if user_id is not None:
        session.add(TermsAcceptance(user_id=user_id, terms_version=TERMS_VERSION))
    await session.commit()
    return SignUpReply()
