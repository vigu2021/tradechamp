import socket

import anyio
import pytest
from pydantic import SecretStr
from redis.exceptions import TimeoutError as ValkeyTimeoutError

from app.core import valkey
from app.core.valkey import create_valkey_client

pytestmark = pytest.mark.anyio


async def test_a_server_that_accepts_but_never_answers_is_given_up_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(valkey, "VALKEY_TIMEOUT_SECONDS", 0.05)

    with socket.create_server(("127.0.0.1", 0)) as silent_server:
        _, port = silent_server.getsockname()
        async with create_valkey_client(SecretStr(f"redis://127.0.0.1:{port}")) as valkey_client:
            with anyio.fail_after(2), pytest.raises(ValkeyTimeoutError):
                await valkey_client.ping()
