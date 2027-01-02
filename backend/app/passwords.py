"""Password rules, hashing and the breached-password check. Never log a password or its hash."""

import asyncio
import hashlib
import logging
import unicodedata

import httpx
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128

BREACH_API = "https://api.pwnedpasswords.com/range/"
BREACH_TIMEOUT_SECONDS = 3

logger = logging.getLogger(__name__)
# httpx logs every URL at INFO, and ours contains part of the password's SHA-1 hash.
logging.getLogger("httpx").setLevel(logging.WARNING)

# OWASP's 19 MiB Argon2id setting. The library's default of 64 MiB per sign-in is a lot for a
# 2 GB server. Each hash records its own settings, so raising these won't break old passwords.
_hasher = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)


class PasswordError(ValueError):
    """The password can't be used. The message is safe to show to the person."""


async def check_new_password(password: str, client: httpx.AsyncClient) -> None:
    """Raises PasswordError if the password is too short, too long or in a known breach."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise PasswordError(f"Use at least {MIN_PASSWORD_LENGTH} characters.")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise PasswordError(f"Use no more than {MAX_PASSWORD_LENGTH} characters.")
    if await is_breached(password, client):
        raise PasswordError("This password has appeared in a data breach. Choose another one.")


async def is_breached(password: str, client: httpx.AsyncClient) -> bool:
    """Asks Have I Been Pwned. If it can't answer, logs that and returns False."""
    # SHA-1 is what the service uses for lookups. It's never how we store a password.
    sha1 = hashlib.sha1(password.encode(), usedforsecurity=False).hexdigest().upper()
    prefix, suffix = sha1[:5], sha1[5:]
    try:
        async with asyncio.timeout(BREACH_TIMEOUT_SECONDS):
            # Padding hides how many matches came back from anyone watching the traffic.
            response = await client.get(BREACH_API + prefix, headers={"Add-Padding": "true"})
        response.raise_for_status()
    except (httpx.HTTPError, TimeoutError) as error:
        # Only the error type: its message can contain the URL.
        logger.warning("Breached-password check skipped: %s", type(error).__name__)
        return False

    # Each line is "<rest of the hash>:<times seen>". Padding lines have a count of 0.
    for line in response.text.splitlines():
        found, _, count = line.partition(":")
        if found == suffix:
            return count.strip() != "0"
    return False


async def hash_password(password: str) -> str:
    # Hashing is slow on purpose, so it runs in a thread to keep the app responsive.
    return await asyncio.to_thread(_hasher.hash, _normalise(password))


async def verify_password(password_hash: str, password: str) -> bool:
    try:
        return await asyncio.to_thread(_hasher.verify, password_hash, _normalise(password))
    except VerifyMismatchError:
        return False


def _normalise(password: str) -> str:
    """Devices can encode the same character, such as é, in different ways. This makes them one."""
    return unicodedata.normalize("NFKC", password)
