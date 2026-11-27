import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import errors, logging_conf
from .config import settings
from .routers import auth, orders, refunds, tickets

# The schema is owned by Alembic (`alembic upgrade head`). The app never creates tables itself.
logging_conf.setup(settings.log_level, settings.secret_values())
log = logging.getLogger("startup")
log.info("config_loaded", extra={"extra_fields": settings.safe_summary()})  # secrets appear only as yes/no
for _warning in settings.startup_warnings:
    log.warning(_warning)

app = FastAPI(title="Support Desk API", version="1.0",
              description="E-commerce support tickets, AI support agent and refund approvals.")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list,
                   allow_methods=["GET", "POST", "PATCH", "OPTIONS"], allow_headers=["Authorization", "Content-Type"])
errors.install(app)
for r in (auth, orders, tickets, refunds):
    app.include_router(r.router)


@app.get("/api/health", tags=["meta"])
def health():
    return {"status": "ok"}
