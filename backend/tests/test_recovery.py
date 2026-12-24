from datetime import datetime, timedelta, timezone


def test_expired_lease_is_before_now() -> None:
    now = datetime.now(timezone.utc)
    expired = now - timedelta(seconds=1)
    assert expired < now


def test_future_lease_is_not_expired() -> None:
    now = datetime.now(timezone.utc)
    future = now + timedelta(seconds=1)
    assert not future < now
