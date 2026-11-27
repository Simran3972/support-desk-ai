import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["APP_ENV"] = "test"
os.environ["BCRYPT_ROUNDS"] = "4"  # fast hashing for tests only (production requires >= 12)
os.environ["AI_PROVIDER"] = "mock"
os.environ["SIMULATE_PAYMENT_FAILURE"] = "false"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed  # noqa: E402


BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def alembic_cfg(url: str | None = None) -> Config:
    cfg = Config(os.path.join(BACKEND, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND, "migrations").replace("%", "%%"))
    if url:
        cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


@pytest.fixture(scope="session", autouse=True)
def migrated_schema():
    """The test schema is built by the real Alembic migrations, not by create_all()."""
    command.upgrade(alembic_cfg(), "head")
    yield


@pytest.fixture(autouse=True)
def fresh_db(migrated_schema):
    with engine.begin() as conn:  # empty every table; ids restart at 1 on SQLite
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
    seed()
    yield


@pytest.fixture()
def client():
    return TestClient(app)


@pytest.fixture()
def db():
    s = SessionLocal()
    yield s
    s.close()


def login(client, email, password="Password@123"):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture()
def alice(client):
    return login(client, "alice@shopdemo.com")


@pytest.fixture()
def bob(client):
    return login(client, "bob@shopdemo.com")


@pytest.fixture()
def staff(client):
    return login(client, "support@shopdemo.com", "Support@123")


def new_ticket(client, headers, order_id=None, subject="Help with my order"):
    r = client.post("/api/tickets", headers=headers, json={"category": "refund", "subject": subject,
                                                            "description": "I need some help please", "order_id": order_id})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def chat(client, headers, ticket_id, text):
    r = client.post(f"/api/tickets/{ticket_id}/messages", headers=headers, json={"content": text})
    return r
