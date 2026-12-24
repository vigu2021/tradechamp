"""Login and signup rate limits: attempt counters in Valkey, counted before the slow password hash or check."""

import hashlib
import ipaddress
import math
from dataclasses import dataclass
from enum import StrEnum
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


class LoginCounter(StrEnum):
    """What login tries are counted by, in the order of the counters in `reserve_login_attempt.lua`."""

    IP = "ip"
    EMAIL_AND_IP = "email_and_ip"
    EMAIL = "email"


@dataclass(frozen=True)
class Refusal:
    """Why an attempt was refused: the counter that is full, and how long until it resets. If several are full, it's
    the one with the longest wait, since the attempt stays blocked until they have all reset."""

    full_counter: LoginCounter
    retry_after_seconds: int


@dataclass(frozen=True)
class LoginAttempt:
    """One attempt: its refusal, if it was refused, and the window it was counted in for each counter, so a
    take-back stays in it."""

    refusal: Refusal | None
    ip_window_ends_at_ms: int
    email_and_ip_window_ends_at_ms: int
    email_window_ends_at_ms: int


async def reserve_login_attempt(valkey_client: Redis, *, email: str, ip: str) -> LoginAttempt:
    """Count one login attempt, before the password is checked, so parallel attempts can't all slip under the limit.

    The tight limit is per email and IP, so a stranger only locks themselves out; the looser email-wide limit stops
    guessing spread across IPs. A refused attempt never counts against the email counters. If several counters
    are full, the refusal carries the one with the longest wait.
    """
    reserve_script = valkey_client.register_script(RESERVE_LOGIN_ATTEMPT_SCRIPT)
    allowed, waits_ms, window_ends_at_ms = await reserve_script(
        keys=_login_keys(email, ip),
        args=[MAX_ATTEMPTS_PER_IP, MAX_ATTEMPTS_PER_EMAIL_AND_IP, MAX_ATTEMPTS_PER_EMAIL, ATTEMPT_WINDOW_SECONDS],
    )

    # Refused: name the full counter with the longest wait, since trying again before then can't work.
    refusal = None
    if not allowed:
        longest_wait_ms, full_counter = max(zip(waits_ms, LoginCounter, strict=True))
        refusal = Refusal(full_counter=full_counter, retry_after_seconds=whole_seconds_to_wait(longest_wait_ms))

    ip_window_ends_at_ms, email_and_ip_window_ends_at_ms, email_window_ends_at_ms = window_ends_at_ms
    return LoginAttempt(
        refusal=refusal,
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


async def reserve_signup_attempt(valkey_client: Redis, *, ip: str) -> int | None:
    """Count one signup attempt for the IP, before the password is hashed. Returns None if it's allowed, or the
    seconds to wait if it's over `MAX_SIGNUPS_PER_IP`.

    Every attempt counts, successful or not: this limits how fast accounts are created, not password guessing.
    The window starts at the first attempt; counting and starting it are one step (MULTI/EXEC).
    """
    async with valkey_client.pipeline(transaction=True) as pipeline:
        pipeline.incr(_signup_ip_key(ip))
        pipeline.expire(_signup_ip_key(ip), SIGNUP_WINDOW_SECONDS, nx=True)
        pipeline.pttl(_signup_ip_key(ip))
        signup_attempts, _, wait_ms = await pipeline.execute()

    if signup_attempts <= MAX_SIGNUPS_PER_IP:
        return None
    return whole_seconds_to_wait(wait_ms)


def whole_seconds_to_wait(wait_ms: int) -> int:
    """Rounded up, and at least 1, so trying again after this long is never too early."""
    return max(1, math.ceil(wait_ms / 1000))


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
