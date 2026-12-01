"""CivicAI FastAPI application entry point.

Run (inside backend/, venv active):
    uvicorn app.main:app --reload
Then open http://localhost:8000/docs for the interactive API documentation.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings, load_json_config
from app.database import SessionLocal, init_db
from app.routers import admin, auth, complaints, intake, misc, officer

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("civicai")
settings = get_settings()


def _escalation_job() -> None:
    from app.services.workflow import run_escalation_check

    db = SessionLocal()
    try:
        run_escalation_check(db)
    except Exception:
        log.exception("Escalation job failed")
        db.rollback()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    scheduler = None
    if settings.scheduler_enabled:
        from apscheduler.schedulers.background import BackgroundScheduler

        minutes = load_json_config("escalation.json").get("check_interval_minutes", 5)
        scheduler = BackgroundScheduler(timezone="UTC")
        scheduler.add_job(_escalation_job, "interval", minutes=minutes, id="escalation", max_instances=1, coalesce=True)
        scheduler.start()
        log.info("Escalation scheduler started (every %s min)", minutes)
    yield
    if scheduler:
        scheduler.shutdown(wait=False)


app = FastAPI(
    title="CivicAI API",
    description="Intelligent Multilingual Public Grievance Management and Department Coordination System",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    return response


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error. Check the backend logs."})


for r in (auth.router, intake.router, complaints.router, officer.router, admin.router, misc.router):
    app.include_router(r)
