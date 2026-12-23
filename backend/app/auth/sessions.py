"""Login sessions in Valkey. The browser holds a random token; Valkey stores only its SHA-256.

`session:<hash>` holds the user ID; `user:<id>:sessions` indexes a user's sessions, each scored by its
expiry time in milliseconds, so "log out everywhere" can find them all.
"""

import hashlib
import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from redis.asyncio import Redis

SESSION_LIFETIME_SECONDS: Final = 7 * 24 * 60 * 60
MAX_SESSIONS_PER_USER: Final = 20
SESSION_KEY_PREFIX: Final = "session:"

CREATE_SESSION_SCRIPT: Final = (Path(__file__).parent / "lua" / "create_session.lua").read_text()
LOGOUT_ALL_SCRIPT: Final = (Path(__file__).parent / "lua" / "logout_all.lua").read_text()


async def create_login_session(valkey_client: Redis, user_id: int) -> str:
    """Store a new session for the user and return its token, for the cookie.

    One step (`create_session.lua`), timed by Valkey's clock: the session and its index entry expire at the
    same moment. Expired entries in the user's index are pruned here, then, past `MAX_SESSIONS_PER_USER`, the
    oldest sessions are logged out, so the index stays small.
    """
    session_token = secrets.token_urlsafe(32)
    session_hash = _hash_token(session_token)
    await valkey_client.register_script(CREATE_SESSION_SCRIPT)(
        keys=[_session_key(session_hash), _index_key(user_id)],
        args=[
            user_id,
            session_hash,
            SESSION_LIFETIME_SECONDS * 1000,
            datetime.now(UTC).isoformat(),
            MAX_SESSIONS_PER_USER,
            SESSION_KEY_PREFIX,
        ],
    )
    return session_token


async def find_login_session_user_id(valkey_client: Redis, session_token: str) -> int | None:
    """The user ID the session belongs to, or None if it expired, was logged out or never existed."""
    session_hash = _hash_token(session_token)
    user_id = await valkey_client.hget(_session_key(session_hash), "user_id")
    if user_id is None:
        return None
    return int(user_id)


async def delete_login_session(valkey_client: Redis, session_token: str) -> int | None:
    """Log out one session. Returns the ID of the user it belonged to, or None if it was already gone."""
    session_hash = _hash_token(session_token)
    stored_user_id = await valkey_client.hget(_session_key(session_hash), "user_id")
    if stored_user_id is None:
        return None

    user_id = int(stored_user_id)
    async with valkey_client.pipeline(transaction=True) as pipeline:
        pipeline.delete(_session_key(session_hash))
        pipeline.zrem(_index_key(user_id), session_hash)
        deleted_keys, _ = await pipeline.execute()

    # Another request can end the same session between the read and the delete; only the one whose delete removed it reports it.
    if deleted_keys == 0:
        return None
    return user_id


async def delete_all_login_sessions(valkey_client: Redis, user_id: int) -> int:
    """Log out every session of the user, in one step (`logout_all.lua`). Returns how many sessions it ended."""
    return await valkey_client.register_script(LOGOUT_ALL_SCRIPT)(keys=[_index_key(user_id)], args=[SESSION_KEY_PREFIX])


def _hash_token(session_token: str) -> str:
    return hashlib.sha256(session_token.encode()).hexdigest()


def _session_key(session_hash: str) -> str:
    return f"{SESSION_KEY_PREFIX}{session_hash}"


def _index_key(user_id: int) -> str:
    return f"user:{user_id}:sessions"
