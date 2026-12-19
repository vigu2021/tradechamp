"""Login rate limit: attempt counters per email and per IP in Valkey, counted before the password check."""

from dataclasses import dataclass
from pathlib import Path
from typing import Final

from redis.asyncio import Redis

MAX_ATTEMPTS_PER_EMAIL: Final = 5
MAX_ATTEMPTS_PER_IP: Final = 20
ATTEMPT_WINDOW_SECONDS: Final = 15 * 60

RELEASE_LOGIN_ATTEMPTS_SCRIPT: Final = (Path(__file__).parent / "lua" / "release_login_attempts.lua").read_text()


@dataclass(frozen=True)
class LoginAttempt:
    """One counted attempt. `ip_window_ends_at_ms` identifies the IP counter's window, so a release only
    takes the attempt back from the window it was counted in."""

    allowed: bool
    ip_window_ends_at_ms: int


async def reserve_login_attempt(valkey_client: Redis, *, email: str, ip: str) -> LoginAttempt:
    """Count one login attempt for the email and the IP, before the password is checked. Not allowed if over a limit.

    Counting first means parallel attempts can't all slip under the limit: each gets its own number.
    The window starts at the first attempt.
    """
    email_key, ip_key = _email_key(email), _ip_key(ip)
    async with valkey_client.pipeline(transaction=True) as pipeline:
        pipeline.incr(email_key)
        pipeline.expire(email_key, ATTEMPT_WINDOW_SECONDS, nx=True)
        pipeline.incr(ip_key)
        pipeline.expire(ip_key, ATTEMPT_WINDOW_SECONDS, nx=True)
        pipeline.pexpiretime(ip_key)
        email_attempts, _, ip_attempts, _, ip_window_ends_at_ms = await pipeline.execute()

    allowed = email_attempts <= MAX_ATTEMPTS_PER_EMAIL and ip_attempts <= MAX_ATTEMPTS_PER_IP
    return LoginAttempt(allowed=allowed, ip_window_ends_at_ms=ip_window_ends_at_ms)


async def release_login_attempts(valkey_client: Redis, login_attempt: LoginAttempt, *, email: str, ip: str) -> None:
    """After a successful login: clear the email's attempts and take back this attempt from the IP, in one step."""
    await valkey_client.register_script(RELEASE_LOGIN_ATTEMPTS_SCRIPT)(
        keys=[_email_key(email), _ip_key(ip)], args=[login_attempt.ip_window_ends_at_ms]
    )


def _email_key(email: str) -> str:
    return f"login_attempts:email:{email}"


def _ip_key(ip: str) -> str:
    return f"login_attempts:ip:{ip}"
