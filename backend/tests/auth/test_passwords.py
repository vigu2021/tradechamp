from typing import Final

import anyio
import httpx2
import pytest

from app.auth import passwords
from app.auth.passwords import hash_password, password_matches
from app.core.errors.codes import AppError, CoreError

pytestmark = pytest.mark.anyio

CONCURRENT_HASHES: Final = 8
SHORT_WAIT_SECONDS: Final = 0.05


async def test_a_hashed_password_matches_only_itself() -> None:
    password_hash = await hash_password("correct horse battery")

    assert await password_matches("correct horse battery", password_hash)
    assert not await password_matches("wrong horse battery", password_hash)


async def test_no_stored_hash_never_matches() -> None:
    assert not await password_matches("dummy password for unknown emails", None)


async def test_health_answers_while_passwords_are_hashed(client: httpx2.AsyncClient) -> None:
    """Hashing runs in worker threads: if it blocked the event loop, /health would wait for every hash."""
    finished_hashes: list[str] = []

    async def hash_one() -> None:
        finished_hashes.append(await hash_password("a password being hashed"))

    async with anyio.create_task_group() as task_group:
        for _ in range(CONCURRENT_HASHES):
            task_group.start_soon(hash_one)
        response = await client.get("/health")
        hashes_finished_when_health_answered = len(finished_hashes)

    assert response.status_code == 200
    assert hashes_finished_when_health_answered < CONCURRENT_HASHES


async def test_waiting_too_long_for_a_hashing_slot_answers_service_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    """A flood of hashes can't make a login wait forever: past the wait limit it gives up, and works again once free."""
    single_slot = anyio.CapacityLimiter(1)
    monkeypatch.setattr(passwords, "_hashing_limiter", single_slot)
    monkeypatch.setattr(passwords, "MAX_HASHING_WAIT_SECONDS", SHORT_WAIT_SECONDS)

    slot_taken = anyio.Event()
    hashing_done = anyio.Event()

    async def hold_the_only_slot() -> None:
        async with single_slot:
            slot_taken.set()
            await hashing_done.wait()

    async with anyio.create_task_group() as task_group:
        task_group.start_soon(hold_the_only_slot)
        await slot_taken.wait()
        with pytest.raises(AppError) as refused:
            await hash_password("a password waiting for a slot")
        hashing_done.set()

    assert refused.value.error_code is CoreError.SERVICE_UNAVAILABLE
    assert await password_matches("correct horse battery", await hash_password("correct horse battery"))
