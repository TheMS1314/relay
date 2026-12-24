from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.config import settings
from app.main import app
from app.worker import delivery_headers

PASSWORD = "local-test-password-never-used-in-production"


def test_dashboard_session_protects_pages_and_rejects_cross_origin_writes(monkeypatch):
    monkeypatch.setattr(settings, "dashboard_password", SecretStr(PASSWORD))
    monkeypatch.setattr(settings, "dashboard_secure_cookie", True)
    origin = "https://relay.test"
    with TestClient(app, base_url=origin, follow_redirects=False) as client:
        assert client.get("/").headers["location"] == "/sign-in"
        assert client.get("/index.html").status_code == 307
        assert client.get("/dashboard-config").status_code == 404
        assert client.get("/v1/summary").status_code == 401
        assert client.post("/dashboard/session", json={"password": PASSWORD}).status_code == 403
        good_origin = {"Origin": origin}
        assert client.post("/dashboard/session", headers=good_origin, json={"password": "wrong"}).status_code == 401
        login = client.post("/dashboard/session", headers=good_origin, json={"password": PASSWORD})
        assert login.status_code == 200 and login.json() == {"signed_in": True}
        cookie = login.headers["set-cookie"]
        assert all(value in cookie for value in ("__Host-relay_session=", "Secure", "HttpOnly", "SameSite=strict"))
        dashboard = client.get("/")
        assert dashboard.status_code == 200
        assert dashboard.headers["cache-control"] == "no-store"
        assert "frame-ancestors 'none'" in dashboard.headers["content-security-policy"]
        assert client.post("/v1/events", headers={"Origin": "https://elsewhere.test"}).status_code == 403
        assert client.delete("/dashboard/session", headers=good_origin).status_code == 204
        assert client.get("/").status_code == 307


def test_unconfigured_dashboard_fails_closed(monkeypatch):
    monkeypatch.setattr(settings, "dashboard_secure_cookie", True)
    monkeypatch.setattr(settings, "dashboard_password", None)
    monkeypatch.setattr(settings, "api_token", None)
    with TestClient(app, base_url="https://relay.test", follow_redirects=False) as client:
        assert client.post("/dashboard/session", headers={"Origin": "https://relay.test"}, json={"password": PASSWORD}).status_code == 503
        assert client.get("/v1/summary", headers={"Authorization": "Bearer dev-token"}).status_code == 401


def test_simulator_credential_is_scoped(monkeypatch):
    origin = "https://relay.test"
    monkeypatch.setattr(settings, "simulator_origin", origin)
    monkeypatch.setattr(settings, "simulator_token", SecretStr("simulator-only"))
    monkeypatch.setattr(settings, "api_token", SecretStr("api-only"))
    assert delivery_headers(f"{origin}/simulate/destination", "destination", "delivery", "event")["Authorization"] == "Bearer simulator-only"
    for endpoint in (f"{origin}/simulate/other", f"{origin}/v1/events", "https://elsewhere.test/simulate/destination"):
        assert "Authorization" not in delivery_headers(endpoint, "destination", "delivery", "event")
    with TestClient(app, base_url=origin) as client:
        assert client.get("/v1/summary", headers={"Authorization": "Bearer simulator-only"}).status_code == 401
