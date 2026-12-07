from collections import defaultdict, deque
from contextlib import asynccontextmanager
import hashlib
import hmac
from pathlib import Path
import time
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.config import settings
from backend.database import SessionLocal, ensure_schema_migrations
from backend.placement.database import ensure_placement_schema_migrations
from backend.routes import academic, chat, constraints, meetings, orchestrator, placement, timetables
from backend.seed import seed_database

_GENERAL_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_EXPENSIVE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_LOGIN_FAIL_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_PUBLIC_API_PATHS = {"/api/health", "/api/auth/status", "/api/auth/login", "/api/auth/logout"}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_schema_migrations()
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()
    if settings.PLACEMENT_AGENT_ENABLED:
        try:
            ensure_placement_schema_migrations()
        except Exception as exc:
            # Placement DB failure must never prevent Timetable service from starting
            print(f"[Placement DB degraded] {exc}")
    yield


app = FastAPI(
    title="Chronos Academic — Agentic College Timetable System",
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


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _resolve_token_identity(provided: str) -> tuple[list[str], str] | None:
    """Derive server-side permissions and opaque user_scope from an authenticated token."""
    tok = (provided or "").strip()
    if not tok:
        return None
    app_tok = (settings.APP_AUTH_TOKEN or "").strip()
    tt_tok = (settings.TIMETABLE_AUTH_TOKEN or "").strip()
    pl_tok = (settings.PLACEMENT_AUTH_TOKEN or "").strip()

    if app_tok and hmac.compare_digest(tok, app_tok):
        return ["timetable", "placement"], "shared_admin"
    if tt_tok and hmac.compare_digest(tok, tt_tok):
        return ["timetable"], "shared_timetable"
    if pl_tok and hmac.compare_digest(tok, pl_tok):
        return ["placement"], "shared_placement"
    return None


def _extract_request_token(request: Request) -> str:
    auth_hdr = request.headers.get("authorization", "")
    if auth_hdr.lower().startswith("bearer "):
        return auth_hdr[7:].strip()
    api_key = request.headers.get("x-api-key", "").strip()
    if api_key:
        return api_key
    return (request.cookies.get("chronos_session") or "").strip()


@app.middleware("http")
async def security_and_rate_limit_middleware(request: Request, call_next):
    path = request.url.path

    # 1. Fail-closed production authentication & server-derived domain permissions
    # Never trust client-supplied X-Agent-Permissions headers as proof of authorization.
    if path.startswith("/api") and path not in _PUBLIC_API_PATHS:
        if settings.is_production and not settings.is_auth_configured:
            return JSONResponse(
                status_code=503,
                content={"detail": "Authentication is not configured for production deployment."},
            )

        if settings.is_auth_configured or not settings.ALLOW_UNAUTHENTICATED_LOCAL:
            provided = _extract_request_token(request)
            identity = _resolve_token_identity(provided)
            if identity is None:
                return JSONResponse(status_code=401, content={"detail": "Authentication required"})
            perms, user_scope = identity
        else:
            perms = ["timetable", "placement"]
            user_scope = "local_dev"

        request.state.permissions = perms
        request.state.user_scope = user_scope

        # Enforce domain-level permissions server-side
        if path.startswith("/api/placement") and "placement" not in perms:
            return JSONResponse(status_code=403, content={"detail": "Placement domain permission required"})

        is_timetable_domain = (
            path.startswith("/api/timetables")
            or path.startswith("/api/constraints")
            or path.startswith("/api/meetings")
            or path == "/api/chat"
            or path.startswith("/api/faculty")
            or path.startswith("/api/subjects")
            or path.startswith("/api/sections")
            or path.startswith("/api/rooms")
            or path.startswith("/api/teaching-assignments")
            or path.startswith("/api/settings")
            or path.startswith("/api/context")
            or path.startswith("/api/dashboard")
            or path.startswith("/api/discrepancies")
            or path.startswith("/api/reference")
        )
        if is_timetable_domain and "timetable" not in perms:
            return JSONResponse(status_code=403, content={"detail": "Timetable domain permission required"})

    # 2. Sliding-window rate limiting on /api routes (skip healthcheck)
    if path.startswith("/api") and path != "/api/health":
        ip = _client_ip(request)
        now = time.monotonic()
        cutoff = now - 60.0

        # Bound memory of IP tracking dicts
        if len(_GENERAL_BUCKETS) > 2000:
            _GENERAL_BUCKETS.clear()
        if len(_EXPENSIVE_BUCKETS) > 2000:
            _EXPENSIVE_BUCKETS.clear()

        is_expensive = (
            request.method == "POST"
            and (
                path == "/api/chat"
                or path == "/api/placement/chat"
                or path == "/api/orchestrator/chat"
                or path == "/api/timetables/generate"
                or path.endswith("/modify")
            )
        )

        gen_q = _GENERAL_BUCKETS[ip]
        while gen_q and gen_q[0] < cutoff:
            gen_q.popleft()
        if len(gen_q) >= max(10, int(settings.RATE_LIMIT_PER_MINUTE)):
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Please wait a minute before retrying."},
            )
        gen_q.append(now)

        if is_expensive:
            exp_q = _EXPENSIVE_BUCKETS[ip]
            while exp_q and exp_q[0] < cutoff:
                exp_q.popleft()
            if len(exp_q) >= max(2, int(settings.EXPENSIVE_RATE_LIMIT_PER_MINUTE)):
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Too many scheduling/AI requests. Please wait before retrying."},
                )
            exp_q.append(now)

    return await call_next(request)


class _LoginRequest(BaseModel):
    token: str


@app.get("/api/auth/status")
def auth_status(request: Request):
    if settings.is_production and not settings.is_auth_configured:
        return {"auth_required": True, "authenticated": False, "permissions": [], "misconfigured": True}
    if not settings.is_auth_configured and settings.ALLOW_UNAUTHENTICATED_LOCAL:
        return {"auth_required": False, "authenticated": True, "permissions": ["timetable", "placement"]}
    tok = _extract_request_token(request)
    identity = _resolve_token_identity(tok)
    return {
        "auth_required": True,
        "authenticated": identity is not None,
        "permissions": identity[0] if identity else [],
    }


@app.post("/api/auth/login")
def auth_login(payload: _LoginRequest, request: Request):
    if settings.is_production and not settings.is_auth_configured:
        return JSONResponse(status_code=503, content={"detail": "Authentication is not configured for production."})
    if not settings.is_auth_configured and settings.ALLOW_UNAUTHENTICATED_LOCAL:
        return {"authenticated": True, "auth_required": False, "permissions": ["timetable", "placement"]}

    ip = _client_ip(request)
    now = time.monotonic()
    cutoff = now - 60.0
    if len(_LOGIN_FAIL_BUCKETS) > 2000:
        _LOGIN_FAIL_BUCKETS.clear()
    fail_q = _LOGIN_FAIL_BUCKETS[ip]
    while fail_q and fail_q[0] < cutoff:
        fail_q.popleft()
    if len(fail_q) >= 5:
        return JSONResponse(
            status_code=429,
            content={"detail": "Too many failed sign-in attempts. Please wait a minute before retrying."},
        )

    tok = payload.token.strip()
    identity = _resolve_token_identity(tok)
    if identity is None:
        fail_q.append(now)
        return JSONResponse(status_code=401, content={"detail": "Invalid access token"})

    fail_q.clear()
    perms, _scope = identity
    resp = JSONResponse(content={"authenticated": True, "auth_required": True, "permissions": perms})
    resp.set_cookie(
        key="chronos_session",
        value=tok,
        httponly=True,
        secure=settings.is_production,
        samesite="lax",
        max_age=86400 * 7,
    )
    return resp


@app.post("/api/auth/logout")
def auth_logout():
    resp = JSONResponse(content={"authenticated": False})
    resp.delete_cookie("chronos_session")
    return resp


app.include_router(academic.router)
app.include_router(constraints.router)
app.include_router(meetings.router)
app.include_router(timetables.router)
app.include_router(chat.router)
app.include_router(placement.router)
app.include_router(orchestrator.router)

FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    dist_root = FRONTEND_DIST.resolve()

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "API endpoint not found"})
        if full_path:
            candidate = (FRONTEND_DIST / full_path).resolve()
            if candidate.is_relative_to(dist_root) and candidate.is_file():
                return FileResponse(str(candidate))
        return FileResponse(str(FRONTEND_DIST / "index.html"))
