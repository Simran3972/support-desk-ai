"""JWT behaviour driven by configuration, and auth compatibility checks."""
from datetime import datetime, timedelta, timezone

import jwt

from app.config import settings
from app.models import User
from tests.conftest import login


def _token(claims, key=None, alg=None):
    return jwt.encode(claims, key or settings.jwt_signing_key, algorithm=alg or settings.jwt_algorithm)


def _claims(sub, **over):
    now = datetime.now(timezone.utc)
    c = {"sub": str(sub), "iat": now, "exp": now + timedelta(minutes=5)}
    c.update(over)
    return c


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def test_login_token_carries_configured_algorithm_expiry_and_iat(client):
    token = login(client, "alice@shopdemo.com")["Authorization"].split()[1]
    header = jwt.get_unverified_header(token)
    data = jwt.decode(token, settings.jwt_signing_key, algorithms=[settings.jwt_algorithm])
    assert header["alg"] == settings.jwt_algorithm and "iat" in data
    assert data["exp"] - data["iat"] == settings.access_token_expire_minutes * 60


def test_expired_token_is_rejected(client, db):
    uid = db.query(User).filter_by(email="alice@shopdemo.com").one().id
    expired = _token(_claims(uid, exp=datetime.now(timezone.utc) - timedelta(minutes=1)))
    r = client.get("/api/orders", headers=_h(expired))
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_token"


def test_token_without_expiry_is_rejected(client, db):
    uid = db.query(User).filter_by(email="alice@shopdemo.com").one().id
    r = client.get("/api/orders", headers=_h(_token({"sub": str(uid)})))
    assert r.status_code == 401


def test_token_signed_with_another_secret_or_algorithm_none_is_rejected(client, db):
    uid = db.query(User).filter_by(email="alice@shopdemo.com").one().id
    assert client.get("/api/orders", headers=_h(_token(_claims(uid), key="x" * 40))).status_code == 401
    unsigned = jwt.encode(_claims(uid), key=None, algorithm="none")
    assert client.get("/api/orders", headers=_h(unsigned)).status_code == 401
    assert client.get("/api/orders", headers=_h("not.a.jwt")).status_code == 401


def test_role_claim_in_token_is_ignored_authorization_uses_database_role(client, db):
    uid = db.query(User).filter_by(email="alice@shopdemo.com").one().id
    forged = _token(_claims(uid, role="admin"))  # validly signed, but alice is a customer in the database
    assert client.get("/api/orders", headers=_h(forged)).status_code == 200
    assert client.get("/api/escalations", headers=_h(forged)).status_code == 403


def test_token_for_deleted_user_is_rejected(client):
    assert client.get("/api/orders", headers=_h(_token(_claims(999999)))).status_code == 401


def test_api_responses_never_contain_secrets(client):
    h = login(client, "alice@shopdemo.com")
    body = client.get("/api/auth/me", headers=h).text + client.get("/openapi.json").text + client.get("/api/health").text
    for secret in settings.secret_values():
        assert secret not in body


def test_password_hash_uses_configured_bcrypt_cost(db):
    user = db.query(User).filter_by(email="alice@shopdemo.com").one()
    assert user.password_hash.startswith(f"$2b${settings.bcrypt_rounds:02d}$")
