import json

import pytest

from app.core.config import LogFormat
from app.core.logging import configure_logging
from app.core.valkey import create_valkey_client
from app.instruments.coin_news import publish_coins_changed
from tests.support.helpers import UNREACHABLE_VALKEY_URL

pytestmark = pytest.mark.anyio


async def test_news_that_cannot_be_sent_is_only_logged(capsys: pytest.CaptureFixture[str]) -> None:
    """The change is saved by then, so it must not look as if it failed."""
    configure_logging(LogFormat.JSON, "INFO")

    async with create_valkey_client(UNREACHABLE_VALKEY_URL) as unreachable_client:
        await publish_coins_changed(unreachable_client)

    assert json.loads(capsys.readouterr().err)["event"] == "coins_changed_not_sent"
