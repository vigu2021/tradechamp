"""Password hashing with argon2, run in worker threads so it never blocks the event loop."""

from functools import cache

import anyio
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

MAX_CONCURRENT_HASHES = 4

_password_hasher = PasswordHasher()
_hashing_limiter = anyio.CapacityLimiter(MAX_CONCURRENT_HASHES)


async def hash_password(password: str) -> str:
    """Hash a password with a fresh salt. The hash holds the salt and the argon2 settings."""
    return await anyio.to_thread.run_sync(_password_hasher.hash, password, limiter=_hashing_limiter)


async def password_matches(password: str, password_hash: str | None) -> bool:
    """Check a password against a stored hash. With no hash (unknown email), checks against a dummy one.

    Both cases take the same time, so response times never reveal which emails have accounts.
    """
    password_is_right = await anyio.to_thread.run_sync(_verify, password_hash, password, limiter=_hashing_limiter)
    return password_is_right and password_hash is not None


def _verify(password_hash: str | None, password: str) -> bool:
    """Runs in a worker thread, so even making the dummy hash (on first use) stays off the event loop."""
    try:
        return _password_hasher.verify(password_hash if password_hash is not None else _dummy_password_hash(), password)
    except VerifyMismatchError:
        return False


@cache
def _dummy_password_hash() -> str:
    return _password_hasher.hash("dummy password for unknown emails")
