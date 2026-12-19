"""Login and signup rate limits: attempt counters in Valkey, counted before the slow password hash or check."""

from dataclasses import dataclass
from pathlib import Path
from typing import Final

from redis.asyncio import Redis

MAX_ATTEMPTS_PER_EMAIL: Final = 5
MAX_ATTEMPTS_PER_IP: Final = 20
ATTEMPT_WINDOW_SECONDS: Final = 15 * 60
MAX_SIGNUPS_PER_IP: Final = 10
SIGNUP_WINDOW_SECONDS: Final = 60 * 60

RESERVE_LOGIN_ATTEMPT_SCRIPT: Final = (Path(__file__).parent / "lua" / "reserve_login_attempt.lua").read_text()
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
    The window starts at the first attempt. One step (`reserve_login_attempt.lua`), IP first: an IP already over
    its limit doesn't count against the email, so it can't lock other people's emails out.
    """
    allowed, ip_window_ends_at_ms = await valkey_client.register_script(RESERVE_LOGIN_ATTEMPT_SCRIPT)(
        keys=[_email_key(email), _ip_key(ip)], args=[MAX_ATTEMPTS_PER_EMAIL, MAX_ATTEMPTS_PER_IP, ATTEMPT_WINDOW_SECONDS]
    )
    return LoginAttempt(allowed=allowed == 1, ip_window_ends_at_ms=ip_window_ends_at_ms)


async def release_login_attempts(valkey_client: Redis, login_attempt: LoginAttempt, *, email: str, ip: str) -> None:
    """After a successful login: clear the email's attempts and take back this attempt from the IP, in one step."""
    await valkey_client.register_script(RELEASE_LOGIN_ATTEMPTS_SCRIPT)(
        keys=[_email_key(email), _ip_key(ip)], args=[login_attempt.ip_window_ends_at_ms]
    )


async def reserve_signup_attempt(valkey_client: Redis, *, ip: str) -> bool:
    """Count one signup attempt for the IP, before the password is hashed. False if over `MAX_SIGNUPS_PER_IP`.

    Every attempt counts, successful or not: this limits how fast accounts are created, not password guessing.
    The window starts at the first attempt; counting and starting it are one step (MULTI/EXEC).
    """
    async with valkey_client.pipeline(transaction=True) as pipeline:
        pipeline.incr(_signup_ip_key(ip))
        pipeline.expire(_signup_ip_key(ip), SIGNUP_WINDOW_SECONDS, nx=True)
        signup_attempts, _ = await pipeline.execute()
    return signup_attempts <= MAX_SIGNUPS_PER_IP


def _email_key(email: str) -> str:
    return f"login_attempts:email:{email}"


def _ip_key(ip: str) -> str:
    return f"login_attempts:ip:{ip}"


def _signup_ip_key(ip: str) -> str:
    return f"signup_attempts:ip:{ip}"
