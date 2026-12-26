import pytest
from pydantic import ValidationError

from app.core.config import Settings
from tests.support.helpers import FAKE_SHORT_PASSWORD


def test_missing_setting_error_does_not_show_the_other_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    for setting in ("WEB_ORIGIN", "DATABASE_URL"):
        monkeypatch.delenv(setting, raising=False)

    with pytest.raises(ValidationError) as missing_setting_error:
        Settings(_env_file=None, valkey_url=f"redis://:{FAKE_SHORT_PASSWORD}@h/0")

    assert FAKE_SHORT_PASSWORD not in str(missing_setting_error.value)
