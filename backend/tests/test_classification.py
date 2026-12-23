from app.classification import classify_http_status


def test_success_statuses_are_delivered() -> None:
    assert classify_http_status(200) == "delivered"
    assert classify_http_status(204) == "delivered"


def test_transient_statuses_are_retryable() -> None:
    assert classify_http_status(408) == "retryable"
    assert classify_http_status(429) == "retryable"
    assert classify_http_status(503) == "retryable"


def test_other_client_errors_are_terminal() -> None:
    assert classify_http_status(400) == "failed"
    assert classify_http_status(404) == "failed"
