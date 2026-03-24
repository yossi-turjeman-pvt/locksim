"""
LockSim FastAPI application entrypoint.
Serves two groups of endpoints from one process:
  - /smartlock, /oauth/* → Nuki-compatible provider API (port 3001)
  - /mgmt/*              → Management API for dashboard (also port 3001 /mgmt prefix, 
                           or mapped to port 3002 via nginx in production)
"""
import time
import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from locksim.database import SessionLocal, ensure_schema
from locksim.config import get_settings
from locksim.core.device_scheduler import bootstrap_lock_timers
from locksim.core.session_auth import get_dashboard_claims
from locksim.management.auth_router import router as mgmt_auth_router
from locksim.providers.nuki.router import router as nuki_router
from locksim.management.router import router as mgmt_router

settings = get_settings()
logger = logging.getLogger("locksim")
logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create all DB tables on startup (Alembic handles migrations, this is a safety net)."""
    ensure_schema()
    bootstrap_lock_timers()
    logger.info("LockSim started. Nuki API: /smartlock, /oauth | Management API: /mgmt")
    yield
    logger.info("LockSim shutting down.")


app = FastAPI(
    title="LockSim",
    description="Open-source digital lock provider API simulator",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# Allow all origins in dev (dashboard, Postman, etc.)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Request logging middleware — captures every request to the inspector
# ---------------------------------------------------------------------------
@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.time()
    body_bytes = await request.body()
    body_str = body_bytes.decode("utf-8", errors="replace")[:4000] if body_bytes else None

    response = await call_next(request)

    duration_ms = (time.time() - start) * 1000

    # Save to DB asynchronously (don't block response)
    try:
        from locksim.models import RequestLog
        from locksim.core.auth import get_account_from_bearer
        db: Session = SessionLocal()
        account_id = None
        claims = get_dashboard_claims(request)
        company_id = claims.get("company_id") if claims else None

        authorization = request.headers.get("authorization")
        if authorization and ("/smartlock" in request.url.path or "/oauth" in request.url.path or "/api/" in request.url.path):
            try:
                account = get_account_from_bearer(db, authorization)
                account_id = account.id
                company_id = account.company_id
            except Exception:
                pass

        log = RequestLog(
            method=request.method,
            path=request.url.path,
            query_string=str(request.url.query),
            request_headers=json.dumps(dict(request.headers)),
            request_body=body_str,
            response_status=response.status_code,
            account_id=account_id,
            company_id=company_id,
            provider="nuki" if "/smartlock" in request.url.path or "/oauth" in request.url.path else None,
            duration_ms=round(duration_ms, 2),
        )
        db.add(log)
        db.commit()
        db.close()
    except Exception as e:
        logger.warning(f"Failed to log request: {e}")

    return response


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------
@app.get("/health", tags=["System"])
def health():
    return {"status": "ok", "service": "locksim", "version": "0.1.0"}


# ---------------------------------------------------------------------------
# Mount routers
# ---------------------------------------------------------------------------
app.include_router(nuki_router)           # /smartlock, /oauth/token
app.include_router(mgmt_auth_router)      # /mgmt/auth/*
app.include_router(mgmt_router)           # /mgmt/*
