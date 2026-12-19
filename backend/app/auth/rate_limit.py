"""Login rate limit: attempt counters per email and per IP in Valkey, counted before the password check."""

from pathlib import Path

from redis.asyncio import Redis

MAX_ATTEMPTS_PER_EMAIL = 5
MAX_ATTEMPTS_PER_IP = 20
ATTEMPT_WINDOW_SECONDS = 15 * 60

_RELEASE_ATTEMPT_SCRIPT = (Path(__file__).parent / "lua" / "release_attempt.lua").read_text()


async def reserve_login_attempt(valkey_client: Redis, *, email: str, ip: str) -> bool:
    """Count one login attempt for the email and the IP, before the password is checked. False if over a limit.

    Counting first means parallel attempts can't all slip under the limit: each gets its own number.
    The window starts at the first attempt.
    """
    email_key, ip_key = _email_key(email), _ip_key(ip)
    async with valkey_client.pipeline(transaction=True) as pipeline:
        pipeline.incr(email_key)
        pipeline.expire(email_key, ATTEMPT_WINDOW_SECONDS, nx=True)
        pipeline.incr(ip_key)
        pipeline.expire(ip_key, ATTEMPT_WINDOW_SECONDS, nx=True)
        email_attempts, _, ip_attempts, _ = await pipeline.execute()
    return email_attempts <= MAX_ATTEMPTS_PER_EMAIL and ip_attempts <= MAX_ATTEMPTS_PER_IP


async def release_login_attempts(valkey_client: Redis, *, email: str, ip: str) -> None:
    """After a successful login: clear the email's attempts and take back this attempt from the IP."""
    await valkey_client.delete(_email_key(email))
    await valkey_client.register_script(_RELEASE_ATTEMPT_SCRIPT)(keys=[_ip_key(ip)])


def _email_key(email: str) -> str:
    return f"login_attempts:email:{email}"


def _ip_key(ip: str) -> str:
    return f"login_attempts:ip:{ip}"
