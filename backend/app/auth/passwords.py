"""Password hashing with argon2, run in worker threads so it never blocks the event loop."""

from collections.abc import Callable
from functools import cache
from typing import Final

import anyio
import structlog
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.core.errors.codes import AppError, CoreError

log = structlog.get_logger()

# Each hash takes 64 MiB and a CPU core for about 40 ms: the limit caps memory under a flood. Revisit for the
# production machine's cores and RAM.
MAX_CONCURRENT_HASHES: Final = 5
MAX_HASHING_WAIT_SECONDS: Final = 5

_password_hasher = PasswordHasher()
_hashing_limiter = anyio.CapacityLimiter(MAX_CONCURRENT_HASHES)


async def hash_password(password: str) -> str:
    """Hash a password with a fresh salt. The hash holds the salt and the argon2 settings.

    Raises `AppError(CoreError.SERVICE_UNAVAILABLE)` if no hashing slot frees up in time.
    """
    return await _run_in_hashing_slot(_password_hasher.hash, password)


async def password_matches(password: str, stored_hash: str | None) -> bool:
    """Whether the password matches the stored hash. No stored hash (unknown email) never matches.

    An unknown email is still checked, against a dummy hash, so it takes as long as a known one and
    response times never reveal which emails have accounts. Raises `AppError(CoreError.SERVICE_UNAVAILABLE)` if
    no hashing slot frees up in time.
    """
    matches_checked_hash = await _run_in_hashing_slot(_verify, password, stored_hash)
    return stored_hash is not None and matches_checked_hash


async def _run_in_hashing_slot[*Args, Result](function: Callable[[*Args], Result], *args: *Args) -> Result:
    """Run in a worker thread once one of the `MAX_CONCURRENT_HASHES` slots is free, so it never blocks the event loop.

    Only the wait for a slot is limited: a hash that has started always finishes. The thread comes with a limiter of
    its own: the default one is shared with all other threaded work, so a hash could wait there again, with no limit.
    """
    try:
        with anyio.fail_after(MAX_HASHING_WAIT_SECONDS):
            await _hashing_limiter.acquire()
    except TimeoutError:
        log.warning("password_hashing_busy")
        raise AppError(CoreError.SERVICE_UNAVAILABLE) from None

    try:
        return await anyio.to_thread.run_sync(function, *args, limiter=anyio.CapacityLimiter(1))
    finally:
        _hashing_limiter.release()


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
