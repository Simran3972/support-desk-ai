"""Alembic migrations: fresh upgrade, model/migration parity, downgrade and re-upgrade."""
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from app.db import Base
from tests.conftest import alembic_cfg

EXPECTED = {"users", "orders", "tickets", "messages", "refunds", "escalations",
            "escalation_decisions", "conversation_states", "audit_events"}


def _url(tmp_path):
    return f"sqlite:///{(tmp_path / 'm.db').as_posix()}"


def test_fresh_upgrade_creates_every_table_and_matches_models(tmp_path):
    url = _url(tmp_path)
    command.upgrade(alembic_cfg(url), "head")
    eng = create_engine(url)
    assert EXPECTED <= set(inspect(eng).get_table_names())
    with eng.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == [], f"models and migrations differ: {diff}"
    eng.dispose()


def test_downgrade_to_base_then_upgrade_again(tmp_path):
    url = _url(tmp_path)
    cfg = alembic_cfg(url)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    eng = create_engine(url)
    assert set(inspect(eng).get_table_names()) <= {"alembic_version"}
    command.upgrade(cfg, "head")
    assert EXPECTED <= set(inspect(eng).get_table_names())
    eng.dispose()


def test_refund_idempotency_key_is_unique_in_the_schema(tmp_path):
    url = _url(tmp_path)
    command.upgrade(alembic_cfg(url), "head")
    eng = create_engine(url)
    uniques = [tuple(u["column_names"]) for u in inspect(eng).get_unique_constraints("refunds")]
    unique_idx = [tuple(i["column_names"]) for i in inspect(eng).get_indexes("refunds") if i.get("unique")]
    assert ("idempotency_key",) in uniques + unique_idx
    eng.dispose()
