from typing import Final

import anyio
import pytest
from redis.asyncio import Redis

from app.auth.rate_limit import (
    MAX_ATTEMPTS_PER_EMAIL,
    MAX_ATTEMPTS_PER_IP,
    MAX_SIGNUPS_PER_IP,
    SIGNUP_WINDOW_SECONDS,
    release_login_attempts,
    reserve_login_attempt,
    reserve_signup_attempt,
)

pytestmark = pytest.mark.anyio

EMAIL: Final = "bob@example.com"
IP: Final = "203.0.113.7"
EMAIL_KEY: Final = f"login_attempts:email:{EMAIL}"
IP_KEY: Final = f"login_attempts:ip:{IP}"


async def test_an_email_is_blocked_after_its_limit(valkey_client: Redis) -> None:
    allowed = [(await reserve_login_attempt(valkey_client, email=EMAIL, ip=IP)).allowed for _ in range(MAX_ATTEMPTS_PER_EMAIL + 1)]

    assert allowed == [True] * MAX_ATTEMPTS_PER_EMAIL + [False]
    assert 0 < await valkey_client.ttl(EMAIL_KEY) <= 15 * 60


async def test_an_ip_is_blocked_after_its_limit_across_emails(valkey_client: Redis) -> None:
    allowed = [
        (await reserve_login_attempt(valkey_client, email=f"user{number}@example.com", ip=IP)).allowed
        for number in range(MAX_ATTEMPTS_PER_IP + 1)
    ]

    assert allowed == [True] * MAX_ATTEMPTS_PER_IP + [False]


async def test_an_ip_over_its_limit_no_longer_counts_against_emails(valkey_client: Redis) -> None:
    for number in range(MAX_ATTEMPTS_PER_IP):
        await reserve_login_attempt(valkey_client, email=f"user{number}@example.com", ip=IP)

    login_attempt = await reserve_login_attempt(valkey_client, email=EMAIL, ip=IP)

    assert not login_attempt.allowed
    assert await valkey_client.exists(EMAIL_KEY) == 0


async def test_attempts_blocked_by_the_email_limit_still_count_against_the_ip(valkey_client: Redis) -> None:
    for _ in range(MAX_ATTEMPTS_PER_IP):
        await reserve_login_attempt(valkey_client, email=EMAIL, ip=IP)

    login_attempt = await reserve_login_attempt(valkey_client, email="someone-else@example.com", ip=IP)

    assert not login_attempt.allowed


async def test_parallel_attempts_cannot_exceed_the_limit(valkey_client: Redis) -> None:
    outcomes: list[bool] = []

    async def attempt() -> None:
        outcomes.append((await reserve_login_attempt(valkey_client, email=EMAIL, ip=IP)).allowed)

    async with anyio.create_task_group() as task_group:
        for _ in range(MAX_ATTEMPTS_PER_EMAIL * 2):
            task_group.start_soon(attempt)

    assert outcomes.count(True) == MAX_ATTEMPTS_PER_EMAIL


async def test_the_block_lifts_when_the_window_ends(valkey_client: Redis) -> None:
    for _ in range(MAX_ATTEMPTS_PER_EMAIL + 1):
        await reserve_login_attempt(valkey_client, email=EMAIL, ip=IP)

    await valkey_client.pexpire(EMAIL_KEY, 1)
    await anyio.sleep(0.05)

    assert (await reserve_login_attempt(valkey_client, email=EMAIL, ip=IP)).allowed


async def test_a_successful_login_clears_the_email_and_takes_one_attempt_back_from_the_ip(valkey_client: Redis) -> None:
    await reserve_login_attempt(valkey_client, email="someone-else@example.com", ip=IP)
    login_attempt = await reserve_login_attempt(valkey_client, email=EMAIL, ip=IP)

    await release_login_attempts(valkey_client, login_attempt, email=EMAIL, ip=IP)

    assert await valkey_client.exists(EMAIL_KEY) == 0
    assert await valkey_client.get(IP_KEY) == "1"


async def test_a_release_after_the_ip_counter_expired_creates_no_negative_counter(valkey_client: Redis) -> None:
    login_attempt = await reserve_login_attempt(valkey_client, email=EMAIL, ip=IP)
    await valkey_client.delete(IP_KEY)

    await release_login_attempts(valkey_client, login_attempt, email=EMAIL, ip=IP)

    assert await valkey_client.exists(IP_KEY) == 0


async def test_a_release_never_takes_an_attempt_from_the_next_window(valkey_client: Redis) -> None:
    """A login that succeeds after its window ended must not refund an attempt counted in the new window."""
    login_attempt = await reserve_login_attempt(valkey_client, email=EMAIL, ip=IP)
    await valkey_client.pexpire(IP_KEY, 1)
    await anyio.sleep(0.05)
    await reserve_login_attempt(valkey_client, email="someone-else@example.com", ip=IP)

    await release_login_attempts(valkey_client, login_attempt, email=EMAIL, ip=IP)

    assert await valkey_client.get(IP_KEY) == "1"


async def test_signups_are_limited_per_ip_within_one_window(valkey_client: Redis) -> None:
    allowed_signups = [await reserve_signup_attempt(valkey_client, ip=IP) for _ in range(MAX_SIGNUPS_PER_IP + 1)]

    assert allowed_signups == [True] * MAX_SIGNUPS_PER_IP + [False]
    assert await reserve_signup_attempt(valkey_client, ip="10.0.0.2")
    assert 0 < await valkey_client.ttl(f"signup_attempts:ip:{IP}") <= SIGNUP_WINDOW_SECONDS
