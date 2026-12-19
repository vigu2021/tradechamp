"""Password hashing with argon2, run in worker threads so it never blocks the event loop."""

from functools import cache
from typing import Final

import anyio
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

MAX_CONCURRENT_HASHES: Final = 4

_password_hasher = PasswordHasher()
_hashing_limiter = anyio.CapacityLimiter(MAX_CONCURRENT_HASHES)


async def hash_password(password: str) -> str:
    """Hash a password with a fresh salt. The hash holds the salt and the argon2 settings."""
    return await anyio.to_thread.run_sync(_password_hasher.hash, password, limiter=_hashing_limiter)


async def password_matches(password: str, stored_hash: str | None) -> bool:
    """Whether the password matches the stored hash. No stored hash (unknown email) never matches.

    An unknown email is still checked, against a dummy hash, so it takes as long as a known one and
    response times never reveal which emails have accounts.
    """
    matches_checked_hash = await anyio.to_thread.run_sync(_verify, password, stored_hash, limiter=_hashing_limiter)
    return stored_hash is not None and matches_checked_hash


def _verify(password: str, stored_hash: str | None) -> bool:
    """Runs in a worker thread, so even making the dummy hash (on first use) stays off the event loop."""
    hash_to_check = stored_hash if stored_hash is not None else _dummy_password_hash()
    try:
        return _password_hasher.verify(hash_to_check, password)
    except VerifyMismatchError:
        return False


@cache
def _dummy_password_hash() -> str:
    return _password_hasher.hash("dummy password for unknown emails")
