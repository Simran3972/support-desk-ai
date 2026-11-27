# Database setup, migrations and backups (Windows / PowerShell)

The application never creates tables. Run `alembic upgrade head` first.

## 1. First-time setup with SQLite (local development)

```powershell
cd support-desk\backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1          # if blocked:  Set-ExecutionPolicy -Scope Process Bypass
pip install -r requirements.txt

alembic upgrade head                  # creates app.db with the full schema
python -m app.seed                    # demo users and orders (safe to repeat)
uvicorn app.main:app --reload         # http://localhost:8000/docs
```

Reset local data completely: stop the server, delete `app.db` (and `app.db-wal`, `app.db-shm` if present), repeat
the three commands.

## 2. PostgreSQL

Docker Compose runs `alembic upgrade head && python -m app.seed` automatically when the backend starts:

```powershell
cd support-desk
copy .env.example .env                # then edit the passwords
docker compose up --build
```

Without Docker, point `DATABASE_URL` at an existing, empty database:

```powershell
$env:DATABASE_URL = "postgresql+psycopg2://support:support_password@localhost:5432/supportdesk"
alembic upgrade head
python -m app.seed
```

## 3. Useful Alembic commands

| Goal | Command |
|---|---|
| Apply everything | `alembic upgrade head` |
| Show current version | `alembic current` |
| Show history | `alembic history` |
| Undo the latest migration | `alembic downgrade -1` |
| Undo everything (drops all tables and data) | `alembic downgrade base` |
| Print the SQL instead of running it | `alembic upgrade head --sql` |
| Create a new migration after changing models | `alembic revision --autogenerate -m "describe change"` then **read the generated file** before applying |

`0001` is the initial snapshot. Never edit it once a database exists; add `0002`, `0003`, ... instead.
Downgrading `0001` drops every table, by design.

## 4. Backups (do this before every `upgrade` or `downgrade` on a database that holds data)

SQLite (stop the server first):
```powershell
Copy-Item app.db "app.db.backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
# if app.db-wal / app.db-shm exist, copy them too, or run:  sqlite3 app.db ".backup backup.db"
```

PostgreSQL in Docker:
```powershell
docker compose exec db pg_dump -U support -d supportdesk -Fc -f /tmp/backup.dump
docker compose cp db:/tmp/backup.dump .\backup.dump
# restore into an empty database:
docker compose cp .\backup.dump db:/tmp/backup.dump
docker compose exec db pg_restore -U support -d supportdesk --clean --if-exists /tmp/backup.dump
```

## 5. Legacy SQL files

`backend/migrations/legacy/*.sql` are the old hand-written index scripts, kept for reference only. They are not
part of the Alembic chain and must not be run: the one-active-refund-per-order index they create conflicts with
partial refunds and no longer exists in the schema.

## 6. Running the Phase 1 tests

```powershell
cd support-desk\backend
python -m pytest -q                                    # SQLite, includes migrations and SQLite concurrency tests
python -m pytest tests/test_migrations.py -q           # only the migration tests
python -m pytest tests/test_refund_concurrency.py -q   # only the SQLite concurrency tests

# PostgreSQL concurrency tests: use a DISPOSABLE empty database. The test runs 'alembic downgrade base' on it.
$env:PG_TEST_URL = "postgresql+psycopg2://support:support_password@localhost:5432/supportdesk_test"
python -m pytest tests/test_refund_concurrency_postgres.py -q
```
