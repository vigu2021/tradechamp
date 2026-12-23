import hashlib
import time
from typing import Final

import anyio
import pytest
from redis.asyncio import Redis

from app.auth import sessions
from app.auth.sessions import (
    MAX_SESSIONS_PER_USER,
    SESSION_LIFETIME_SECONDS,
    create_login_session,
    delete_all_login_sessions,
    delete_login_session,
    find_login_session_user_id,
)

pytestmark = pytest.mark.anyio

USER_ID: Final = 42
INDEX_KEY: Final = f"user:{USER_ID}:sessions"
RACE_ROUNDS: Final = 20


async def test_a_session_finds_its_user_and_stores_only_the_token_hash(valkey_client: Redis) -> None:
    session_token = await create_login_session(valkey_client, USER_ID)

    session_hash = hashlib.sha256(session_token.encode()).hexdigest()
    session_key = f"session:{session_hash}"
    assert await find_login_session_user_id(valkey_client, session_token) == USER_ID
    assert sorted(await _keys_matching(valkey_client, "*")) == [session_key, INDEX_KEY]
    stored_session = await valkey_client.hgetall(session_key)
    assert sorted(stored_session) == ["created_at", "user_id"]
    assert stored_session["user_id"] == str(USER_ID)
    assert await valkey_client.zrange(INDEX_KEY, 0, -1) == [session_hash]
    session_expires_at_ms = await valkey_client.pexpiretime(session_key)
    assert await valkey_client.zscore(INDEX_KEY, session_hash) == session_expires_at_ms
    assert await valkey_client.pexpiretime(INDEX_KEY) == session_expires_at_ms
    assert SESSION_LIFETIME_SECONDS - 5 < await valkey_client.ttl(session_key) <= SESSION_LIFETIME_SECONDS


async def test_an_unknown_token_has_no_user(valkey_client: Redis) -> None:
    assert await find_login_session_user_id(valkey_client, "never-issued") is None


async def test_deleting_a_session_returns_its_user_and_twice_is_fine(valkey_client: Redis) -> None:
    session_token = await create_login_session(valkey_client, USER_ID)

    assert await delete_login_session(valkey_client, session_token) == USER_ID
    assert await delete_login_session(valkey_client, session_token) is None

    assert await find_login_session_user_id(valkey_client, session_token) is None
    assert await valkey_client.zcard(INDEX_KEY) == 0


async def test_parallel_deletes_of_one_session_report_it_ended_once(valkey_client: Redis) -> None:
    for _ in range(RACE_ROUNDS):
        session_token = await create_login_session(valkey_client, USER_ID)
        reported_user_ids: list[int | None] = []

        async with anyio.create_task_group() as task_group:
            for _ in range(3):
                task_group.start_soon(_delete_and_record, valkey_client, session_token, reported_user_ids)

        assert sorted(reported_user_ids, key=str) == [USER_ID, None, None]


async def test_deleting_all_sessions_ends_every_one(valkey_client: Redis) -> None:
    session_tokens = [await create_login_session(valkey_client, USER_ID) for _ in range(3)]

    ended_sessions = await delete_all_login_sessions(valkey_client, USER_ID)

    assert ended_sessions == len(session_tokens)
    assert [await find_login_session_user_id(valkey_client, session_token) for session_token in session_tokens] == [None] * 3
    assert await valkey_client.exists(INDEX_KEY) == 0


async def test_deleting_all_sessions_counts_only_sessions_that_still_existed(valkey_client: Redis) -> None:
    await create_login_session(valkey_client, USER_ID)
    await valkey_client.zadd(INDEX_KEY, {"expired-not-yet-pruned": (time.time() - 60) * 1000})

    assert await delete_all_login_sessions(valkey_client, USER_ID) == 1


async def test_a_new_session_prunes_expired_entries_from_the_index(valkey_client: Redis) -> None:
    await valkey_client.zadd(INDEX_KEY, {"long-expired-session": (time.time() - 60) * 1000})

    await create_login_session(valkey_client, USER_ID)

    assert await valkey_client.zscore(INDEX_KEY, "long-expired-session") is None
    assert await valkey_client.zcard(INDEX_KEY) == 1


async def test_a_login_past_the_cap_logs_out_the_oldest_session(valkey_client: Redis) -> None:
    """The first login lands a few milliseconds earlier: sessions created in the same millisecond tie."""
    session_tokens = [await create_login_session(valkey_client, USER_ID)]
    await anyio.sleep(0.002)
    session_tokens += [await create_login_session(valkey_client, USER_ID) for _ in range(MAX_SESSIONS_PER_USER)]

    assert await find_login_session_user_id(valkey_client, session_tokens[0]) is None
    assert [await find_login_session_user_id(valkey_client, session_token) for session_token in session_tokens[1:]] == [
        USER_ID
    ] * MAX_SESSIONS_PER_USER
    assert await valkey_client.zcard(INDEX_KEY) == MAX_SESSIONS_PER_USER
    assert len(await _keys_matching(valkey_client, "session:*")) == MAX_SESSIONS_PER_USER


async def test_a_login_past_the_cap_keeps_the_new_session_when_older_ones_outlive_it(valkey_client: Redis) -> None:
    """Sessions from before a lifetime change, or a clock step back, can expire after the new one: it must still stay."""
    later_than_any_new_session_ms = int((time.time() + SESSION_LIFETIME_SECONDS + 3600) * 1000)
    await valkey_client.zadd(
        INDEX_KEY, {f"outliving-session-{number}": later_than_any_new_session_ms for number in range(MAX_SESSIONS_PER_USER)}
    )

    session_token = await create_login_session(valkey_client, USER_ID)

    assert await find_login_session_user_id(valkey_client, session_token) == USER_ID
    assert await valkey_client.zcard(INDEX_KEY) == MAX_SESSIONS_PER_USER


async def test_a_new_session_never_shortens_the_index_expiry(valkey_client: Redis) -> None:
    """If Valkey's clock steps back, a new session must not cut short the index of a longer-lived one."""
    later_than_any_new_session_ms = int((time.time() + SESSION_LIFETIME_SECONDS + 3600) * 1000)
    await valkey_client.zadd(INDEX_KEY, {"longer-lived-session": later_than_any_new_session_ms})
    await valkey_client.pexpireat(INDEX_KEY, later_than_any_new_session_ms)

    await create_login_session(valkey_client, USER_ID)

    assert await valkey_client.pexpiretime(INDEX_KEY) == later_than_any_new_session_ms


async def test_logging_out_everywhere_while_logging_in_leaves_no_session_outside_the_index(valkey_client: Redis) -> None:
    """Every surviving session must be in the index, or a later "log out everywhere" would miss it.

    Zero survivors is fine: "log out everywhere" may run after every login.
    """
    for _ in range(RACE_ROUNDS):
        async with anyio.create_task_group() as task_group:
            for _ in range(3):
                task_group.start_soon(create_login_session, valkey_client, USER_ID)
            task_group.start_soon(delete_all_login_sessions, valkey_client, USER_ID)
            for _ in range(3):
                task_group.start_soon(create_login_session, valkey_client, USER_ID)

        surviving_session_keys = await _keys_matching(valkey_client, "session:*")
        for session_key in surviving_session_keys:
            assert await valkey_client.zscore(INDEX_KEY, session_key.removeprefix("session:")) is not None


async def test_the_scripts_find_sessions_by_the_prefix_python_uses(valkey_client: Redis, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sessions, "SESSION_KEY_PREFIX", "renamed_session:")

    for _ in range(MAX_SESSIONS_PER_USER + 1):
        await create_login_session(valkey_client, USER_ID)
    assert len(await _keys_matching(valkey_client, "renamed_session:*")) == MAX_SESSIONS_PER_USER

    assert await delete_all_login_sessions(valkey_client, USER_ID) == MAX_SESSIONS_PER_USER
    assert await _keys_matching(valkey_client, "*") == []


async def _keys_matching(valkey_client: Redis, pattern: str) -> list[str]:
    """The client decodes responses to `str`; the library's type says `bytes | str`, so this narrows it."""
    return [key.decode() if isinstance(key, bytes) else key for key in await valkey_client.keys(pattern)]


async def _delete_and_record(valkey_client: Redis, session_token: str, reported_user_ids: list[int | None]) -> None:
    reported_user_ids.append(await delete_login_session(valkey_client, session_token))
