import pytest

from app.security import validate_destination_url


def test_destination_url_requires_http_scheme() -> None:
    with pytest.raises(ValueError):
        validate_destination_url("ftp://example.com/hook")


def test_private_destination_is_allowed_in_local_mode() -> None:
    assert validate_destination_url("http://127.0.0.1:8100/simulate", allow_private=True)
