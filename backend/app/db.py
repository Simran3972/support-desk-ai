from sqlalchemy import MetaData, create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings

# Deterministic constraint names: required for reliable Alembic downgrades and
# for SQLite batch migrations later. The initial migration uses the same names.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

IS_SQLITE = settings.database_url.startswith("sqlite")
# timeout = SQLite busy timeout in seconds: a writer waits for the lock instead of failing at once.
_args = {"check_same_thread": False, "timeout": 30} if IS_SQLITE else {}
engine = create_engine(settings.database_url, connect_args=_args, pool_pre_ping=True)

if IS_SQLITE:
    _in_memory = ":memory:" in settings.database_url or settings.database_url in ("sqlite://", "sqlite:///")

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")  # SQLite ignores foreign keys unless this is set per connection
        if not _in_memory:
            cur.execute("PRAGMA journal_mode=WAL")  # readers do not block the single writer
        cur.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
