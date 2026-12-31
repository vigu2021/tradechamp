import pytest

from app.core.valkey import VALKEY_TIMEOUT_SECONDS, create_valkey_client
from tests.support.helpers import make_test_settings

pytestmark = pytest.mark.anyio


async def test_neither_connecting_nor_an_answer_is_waited_for_longer_than_the_limit() -> None:
    async with create_valkey_client(make_test_settings().valkey_url) as valkey_client:
        connection_options = valkey_client.connection_pool.connection_kwargs

    assert connection_options["socket_connect_timeout"] == VALKEY_TIMEOUT_SECONDS
    assert connection_options["socket_timeout"] == VALKEY_TIMEOUT_SECONDS
