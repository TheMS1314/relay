from secrets import compare_digest, token_urlsafe

from fastapi import HTTPException, Request
from itsdangerous import BadData, URLSafeTimedSerializer

from .config import settings

SESSION_AGE = 8 * 60 * 60
NO_STORE = {"Cache-Control": "no-store"}


def session_cookie_name() -> str:
    return "__Host-relay_session" if settings.dashboard_secure_cookie else "relay_session"


def same_origin(request: Request) -> bool:
    scheme = "https" if settings.dashboard_secure_cookie else request.url.scheme
    return request.headers.get("origin") == f"{scheme}://{request.url.netloc}"


def password_matches(candidate: str) -> bool:
    password = settings.dashboard_password
    return password is not None and compare_digest(candidate.encode(), password.get_secret_value().encode())


def bearer_matches(request: Request, secret) -> bool:
    if secret is None:
        return False
    value = request.headers.get("authorization", "")
    return compare_digest(value.encode(), f"Bearer {secret.get_secret_value()}".encode())


def session_serializer() -> URLSafeTimedSerializer:
    if settings.dashboard_password is None:
        raise HTTPException(status_code=503, detail="Dashboard access is not configured")
    return URLSafeTimedSerializer(settings.dashboard_password.get_secret_value(), salt="relay-dashboard-session-v1")


def create_session() -> str:
    return session_serializer().dumps(token_urlsafe(24))


def has_dashboard_session(request: Request) -> bool:
    cookie = request.cookies.get(session_cookie_name())
    if cookie is None or settings.dashboard_password is None:
        return False
    try:
        session_serializer().loads(cookie, max_age=SESSION_AGE)
    except BadData:
        return False
    return True


async def require_api_token(request: Request) -> None:
    if bearer_matches(request, settings.api_token):
        return
    if has_dashboard_session(request):
        if request.method not in {"GET", "HEAD"} and not same_origin(request):
            raise HTTPException(status_code=403, detail="Invalid request origin")
        return
    raise HTTPException(status_code=401, detail="Sign-in or API token required")


async def require_simulator_access(request: Request) -> None:
    if not bearer_matches(request, settings.simulator_token):
        await require_api_token(request)
