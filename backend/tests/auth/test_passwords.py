from typing import Final

import anyio
import httpx2
import pytest

from app.auth.passwords import hash_password, password_matches

pytestmark = pytest.mark.anyio

CONCURRENT_HASHES: Final = 8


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
