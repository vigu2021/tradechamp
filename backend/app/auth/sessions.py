"""Login sessions in Valkey. The browser holds a random token; Valkey stores only its SHA-256.

`session:<hash>` holds the user ID; `user:<id>:sessions` indexes a user's sessions, each scored by its
expiry time, so "log out everywhere" can find them all.
"""

import hashlib
import secrets
import time
from datetime import UTC, datetime
from pathlib import Path

from redis.asyncio import Redis

SESSION_LIFETIME_SECONDS = 30 * 24 * 60 * 60

_LOGOUT_ALL_SCRIPT = (Path(__file__).parent / "lua" / "logout_all.lua").read_text()


async def create_session(valkey_client: Redis, user_id: int) -> str:
    """Store a new session for the user and return its token, for the cookie.

    One transaction: no other client's commands run in between. Expired entries in the user's index
    are pruned here, so the index can't grow forever.
    """
    session_token = secrets.token_urlsafe(32)
    session_hash = _hash_token(session_token)
    now = time.time()
    session_key, index_key = _session_key(session_hash), _index_key(user_id)
    async with valkey_client.pipeline(transaction=True) as pipeline:
        pipeline.hset(session_key, mapping={"user_id": user_id, "created_at": datetime.now(UTC).isoformat()})
        pipeline.expire(session_key, SESSION_LIFETIME_SECONDS)
        pipeline.zadd(index_key, {session_hash: now + SESSION_LIFETIME_SECONDS})
        pipeline.zremrangebyscore(index_key, "-inf", now)
        pipeline.expire(index_key, SESSION_LIFETIME_SECONDS)
        await pipeline.execute()
    return session_token


async def find_session_user_id(valkey_client: Redis, session_token: str) -> int | None:
    """The user ID the session belongs to, or None if it expired, was logged out or never existed."""
    user_id = await valkey_client.hget(_session_key(_hash_token(session_token)), "user_id")
    return int(user_id) if user_id is not None else None


async def delete_session(valkey_client: Redis, session_token: str) -> None:
    """Log out one session. Does nothing if it is already gone."""
    session_hash = _hash_token(session_token)
    user_id = await valkey_client.hget(_session_key(session_hash), "user_id")
    if user_id is None:
        return
    async with valkey_client.pipeline(transaction=True) as pipeline:
        pipeline.delete(_session_key(session_hash))
        pipeline.zrem(_index_key(int(user_id)), session_hash)
        await pipeline.execute()


async def delete_all_sessions(valkey_client: Redis, user_id: int) -> int:
    """Log out every session of the user, in one step (`logout_all.lua`). Returns how many there were."""
    return await valkey_client.register_script(_LOGOUT_ALL_SCRIPT)(keys=[_index_key(user_id)])


def _hash_token(session_token: str) -> str:
    return hashlib.sha256(session_token.encode()).hexdigest()


def _session_key(session_hash: str) -> str:
    return f"session:{session_hash}"


def _index_key(user_id: int) -> str:
    return f"user:{user_id}:sessions"
