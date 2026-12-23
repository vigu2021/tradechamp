"""Login and signup rate limits: attempt counters in Valkey, counted before the slow password hash or check."""

import hashlib
import ipaddress
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from redis.asyncio import Redis

MAX_ATTEMPTS_PER_IP: Final = 20
MAX_ATTEMPTS_PER_EMAIL_AND_IP: Final = 5
MAX_ATTEMPTS_PER_EMAIL: Final = 50
ATTEMPT_WINDOW_SECONDS: Final = 15 * 60
MAX_SIGNUPS_PER_IP: Final = 10
SIGNUP_WINDOW_SECONDS: Final = 60 * 60

RESERVE_LOGIN_ATTEMPT_SCRIPT: Final = (Path(__file__).parent / "lua" / "reserve_login_attempt.lua").read_text()
TAKE_BACK_LOGIN_ATTEMPT_SCRIPT: Final = (Path(__file__).parent / "lua" / "take_back_login_attempt.lua").read_text()


@dataclass(frozen=True)
class LoginAttempt:
    """One counted attempt, with the window it was counted in for each counter, so a take-back stays in it."""

    allowed: bool
    ip_window_ends_at_ms: int
    email_and_ip_window_ends_at_ms: int
    email_window_ends_at_ms: int


async def reserve_login_attempt(valkey_client: Redis, *, email: str, ip: str) -> LoginAttempt:
    """Count one login attempt, before the password is checked, so parallel attempts can't all slip under the limit.

    The tight limit is per email and IP, so a stranger only locks themselves out; the looser email-wide limit stops
    guessing spread across IPs. A refused attempt never counts against the email counters.
    """
    reserve_script = valkey_client.register_script(RESERVE_LOGIN_ATTEMPT_SCRIPT)
    allowed, ip_window_ends_at_ms, email_and_ip_window_ends_at_ms, email_window_ends_at_ms = await reserve_script(
        keys=_login_keys(email, ip),
        args=[MAX_ATTEMPTS_PER_IP, MAX_ATTEMPTS_PER_EMAIL_AND_IP, MAX_ATTEMPTS_PER_EMAIL, ATTEMPT_WINDOW_SECONDS],
    )
    return LoginAttempt(
        allowed=allowed == 1,
        ip_window_ends_at_ms=ip_window_ends_at_ms,
        email_and_ip_window_ends_at_ms=email_and_ip_window_ends_at_ms,
        email_window_ends_at_ms=email_window_ends_at_ms,
    )


async def take_back_login_attempt(valkey_client: Redis, login_attempt: LoginAttempt, *, email: str, ip: str, succeeded: bool) -> None:
    """Take the attempt back from each counter. After a success, also clear the email-and-IP counter; never the
    email-wide one, so a success can't reset guessing spread across IPs."""
    await valkey_client.register_script(TAKE_BACK_LOGIN_ATTEMPT_SCRIPT)(
        keys=_login_keys(email, ip),
        args=[
            login_attempt.ip_window_ends_at_ms,
            login_attempt.email_and_ip_window_ends_at_ms,
            login_attempt.email_window_ends_at_ms,
            int(succeeded),
        ],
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


def _login_keys(email: str, ip: str) -> list[str]:
    client = _rate_limited_client(ip)
    email_hash = _hash_email(email)
    return [f"login_attempts:ip:{client}", f"login_attempts:email_and_ip:{email_hash}:{client}", f"login_attempts:email:{email_hash}"]


def _signup_ip_key(ip: str) -> str:
    return f"signup_attempts:ip:{_rate_limited_client(ip)}"


def _hash_email(email: str) -> str:
    """Keeps emails out of Valkey's key names, where key listings and monitoring show them. Not a secret: a guessed
    email can still be checked against it."""
    return hashlib.sha256(email.encode()).hexdigest()


def _rate_limited_client(ip: str) -> str:
    """The client an IP counts as: the IP itself, or for IPv6 its /64 network, the usual unit a provider assigns,
    within which addresses can be rotated freely. Devices sharing a /64 share its limits, like devices behind one
    IPv4 address. Anything that isn't an IP counts as given."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ip

    if isinstance(address, ipaddress.IPv4Address):
        return ip

    # An IPv4 client on a dual-stack socket arrives as ::ffff:a.b.c.d: count it as that IPv4 address.
    if address.ipv4_mapped is not None:
        return str(address.ipv4_mapped)

    return str(ipaddress.IPv6Network((address, 64), strict=False))
