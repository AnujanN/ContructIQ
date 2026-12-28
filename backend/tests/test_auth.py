import time
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.projects import transaction

client = TestClient(app)
ISSUER = "http://127.0.0.1:54321"


@pytest.fixture
def signed(monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_issuer", ISSUER)
    key = ec.generate_private_key(ec.SECP256R1())
    public = jwt.PyJWK.from_json(jwt.algorithms.ECAlgorithm.to_jwk(key.public_key()))

    def lookup(self, kid):
        if kid != "test":
            raise jwt.PyJWKClientError("Unknown key")
        return public

    monkeypatch.setattr(jwt.PyJWKClient, "get_signing_key", lookup)

    def sign(*, kid="test", wrong_key=False, omit=None, **changes):
        now = int(time.time())
        claims = {
            "sub": str(uuid4()),
            "session_id": str(uuid4()),
            "aud": "authenticated",
            "iss": ISSUER,
            "iat": now,
            "exp": now + 3600,
            "role": "authenticated",
            **changes,
        }
        if omit:
            del claims[omit]
        signer = ec.generate_private_key(ec.SECP256R1()) if wrong_key else key
        token = jwt.encode(claims, signer, algorithm="ES256", headers={"kid": kid})
        return {"Authorization": "Bearer " + token}

    return sign


@pytest.mark.parametrize(
    "change",
    [
        {"wrong_key": True},
        {"kid": "unknown"},
        {"sub": "bad-id"},
        {"session_id": "bad-id"},
        {"omit": "session_id"},
        {"omit": "exp"},
        {"omit": "iss"},
        {"iss": "https://wrong.example"},
        {"aud": "other"},
        {"role": "anon"},
        {"exp": int(time.time()) - 1},
        {"iat": int(time.time()) + 3600},
    ],
)
def test_reject_invalid_sessions(signed, change):
    assert client.get("/api/v1/users/me", headers=signed(**change)).status_code == 401


def test_require_verified_session():
    for path in ["/organizations", f"/organizations/{uuid4()}/projects", f"/projects/{uuid4()}"]:
        assert client.get("/api/v1" + path).status_code == 401
    assert client.post("/api/v1/organizations", json={"name": "Test"}).status_code == 401
    headers = {"Authorization": "Bearer invalid"}
    assert client.get("/api/v1/users/me", headers=headers).status_code == 401


def test_current_user(signed, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, transaction, lambda: None)
    uid = str(uuid4())
    result = client.get("/api/v1/users/me", headers=signed(sub=uid))
    assert result.json() == {"id": uid, "email": None}


@pytest.mark.parametrize(
    "body",
    [
        {"name": "  "},
        {"name": "x" * 121},
        {"name": "a\x00b"},
        {"name": "Test", "role": "owner"},
        {"name": "Test", "user_id": str(uuid4())},
        {"name": "Test", "organization_id": str(uuid4())},
    ],
)
def test_reject_invalid_or_forged_fields(signed, body):
    app.dependency_overrides[transaction] = lambda: None
    try:
        result = client.post("/api/v1/organizations", headers=signed(), json=body)
        assert result.status_code == 422
    finally:
        del app.dependency_overrides[transaction]
