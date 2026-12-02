from datetime import datetime, timedelta, timezone
import jwt
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app


def _make_hs256_token(user_id: str, secret: str = "test-secret-key-at-least-32-bytes-long") -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "email": f"{user_id}@example.com",
        "aud": "authenticated",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=1)).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def test_endpoints_require_jwt():
    client = TestClient(app)
    assert client.get("/datasets").status_code == 401
    assert client.get("/datasets/some-id").status_code == 401
    assert client.patch("/datasets/some-id", json={"name": "New"}).status_code == 401
    assert client.delete("/datasets/some-id").status_code == 401


def test_invalid_jwt_rejected():
    def override_settings():
        return Settings(
            supabase_url="https://example.supabase.co",
            supabase_anon_key="anon",
            supabase_jwt_secret="test-secret-key-at-least-32-bytes-long",
        )

    app.dependency_overrides[get_settings] = override_settings
    try:
        client = TestClient(app)
        resp = client.get("/datasets", headers={"Authorization": "Bearer not-a-valid-jwt"})
        assert resp.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_valid_hs256_jwt_passes_auth_dependency(monkeypatch):
    secret = "test-secret-key-at-least-32-bytes-long"

    def override_settings():
        return Settings(
            supabase_url="https://example.supabase.co",
            supabase_anon_key="anon",
            supabase_jwt_secret=secret,
        )

    class FakeTable:
        def select(self, *args, **kwargs):
            return self

        def eq(self, *args, **kwargs):
            return self

        def order(self, *args, **kwargs):
            return self

        def execute(self):
            class Resp:
                data = []

            return Resp()

    class FakeSupabase:
        def table(self, name: str):
            return FakeTable()

    monkeypatch.setattr("app.routers.datasets.get_user_supabase_client", lambda token, s: FakeSupabase())
    app.dependency_overrides[get_settings] = override_settings
    try:
        token = _make_hs256_token("user-123", secret=secret)
        client = TestClient(app)
        resp = client.get("/datasets", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert resp.json() == {"datasets": []}
    finally:
        app.dependency_overrides.clear()
