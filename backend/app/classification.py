RETRYABLE_STATUS_CODES = {408, 429}


def classify_http_status(status_code: int) -> str:
    if status_code == 408 or status_code == 429 or status_code >= 500:
        return "retryable"
    if 200 <= status_code < 300:
        return "delivered"
    return "failed"
