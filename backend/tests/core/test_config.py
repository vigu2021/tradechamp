import pytest
from pydantic import ValidationError

from app.core.config import Settings


@pytest.mark.parametrize(
    "web_origin",
    [
        "http://localhost:3000",
        "https://tradechamp.app",
        "https://app.tradechamp.app:8443",
    ],
)
def test_exact_web_origins_are_accepted(web_origin: str) -> None:
    settings = Settings(_env_file=None, web_origin=web_origin)

    assert settings.web_origin == web_origin


@pytest.mark.parametrize(
    "web_origin",
    [
        "*",
        "null",
        "",
        "localhost:3000",
        "ftp://tradechamp.app",
        "https://tradechamp.app/",
        "https://tradechamp.app/app",
        "https://tradechamp.app?next=1",
        "https://tradechamp.app#top",
        "https://someone@tradechamp.app",
    ],
)
def test_other_web_origins_are_rejected(web_origin: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, web_origin=web_origin)
