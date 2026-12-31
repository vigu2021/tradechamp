import threading
from typing import Final

import anyio
import httpx2
import pytest

from app.auth import passwords
from app.auth.passwords import hash_password, password_matches
from app.core.errors.codes import AppError, CoreError

pytestmark = pytest.mark.anyio

HASHING_TIMEOUT_SECONDS: Final = 5
SHORT_WAIT_SECONDS: Final = 0.05


async def test_a_hashed_password_matches_only_itself() -> None:
    password_hash = await hash_password("correct horse battery")

    assert await password_matches("correct horse battery", password_hash)
    assert not await password_matches("wrong horse battery", password_hash)


async def test_no_stored_hash_never_matches() -> None:
    assert not await password_matches("dummy password for unknown emails", None)


async def test_health_answers_while_a_password_is_hashed(client: httpx2.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """The hash is held until /health has answered: if hashing blocked the event loop, it would never be released in time."""
    held_hasher = _HeldHasher()
    monkeypatch.setattr(passwords, "_password_hasher", held_hasher)

    async with anyio.create_task_group() as task_group:
        task_group.start_soon(hash_password, "a password being hashed")
        assert await anyio.to_thread.run_sync(held_hasher.started.wait, HASHING_TIMEOUT_SECONDS)
        response = await client.get("/health")
        held_hasher.released.set()

    assert response.status_code == 200
    assert held_hasher.was_released_in_time


async def test_hashing_never_waits_for_the_threads_other_work_shares() -> None:
    shared_limiter = anyio.to_thread.current_default_thread_limiter()
    shared_threads = shared_limiter.total_tokens
    other_work = object()
    shared_limiter.total_tokens = 1
    shared_limiter.acquire_on_behalf_of_nowait(other_work)
    try:
        with anyio.fail_after(HASHING_TIMEOUT_SECONDS):
            await hash_password("a password hashed while other threads are busy")
    finally:
        shared_limiter.release_on_behalf_of(other_work)
        shared_limiter.total_tokens = shared_threads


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


async def test_a_hash_that_has_started_finishes_however_long_it_takes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the wait for a slot is limited."""
    held_hasher = _HeldHasher()
    monkeypatch.setattr(passwords, "_password_hasher", held_hasher)
    monkeypatch.setattr(passwords, "MAX_HASHING_WAIT_SECONDS", SHORT_WAIT_SECONDS)

    async def release_after_the_wait_limit() -> None:
        assert await anyio.to_thread.run_sync(held_hasher.started.wait, HASHING_TIMEOUT_SECONDS)
        await anyio.sleep(2 * SHORT_WAIT_SECONDS)
        held_hasher.released.set()

    async with anyio.create_task_group() as task_group:
        task_group.start_soon(release_after_the_wait_limit)
        assert await hash_password("a slow password") == "hash of a slow password"


class _HeldHasher:
    """Stands in for the argon2 hasher: `hash` holds its thread until the test releases it."""

    def __init__(self) -> None:
        self.started = threading.Event()
        self.released = threading.Event()
        self.was_released_in_time = False

    def hash(self, password: str) -> str:
        self.started.set()
        self.was_released_in_time = self.released.wait(HASHING_TIMEOUT_SECONDS)
        return f"hash of {password}"
