from collections import defaultdict, deque
from contextlib import asynccontextmanager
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


@app.middleware("http")
async def security_and_rate_limit_middleware(request: Request, call_next):
    path = request.url.path

    # 1. Optional token authentication for public exposure (when APP_AUTH_TOKEN is set)
    expected_token = (settings.APP_AUTH_TOKEN or "").strip()
    if expected_token and path.startswith("/api") and path not in _PUBLIC_API_PATHS:
        provided = ""
        auth_hdr = request.headers.get("authorization", "")
        if auth_hdr.lower().startswith("bearer "):
            provided = auth_hdr[7:].strip()
        if not provided:
            provided = request.headers.get("x-api-key", "").strip()
        if not provided:
            provided = (request.cookies.get("chronos_session") or "").strip()

        if not provided or not hmac.compare_digest(provided, expected_token):
            return JSONResponse(status_code=401, content={"detail": "Authentication required"})

    # 1b. Domain-level permission guard when X-Agent-Permissions header is supplied
    perm_hdr = request.headers.get("x-agent-permissions")
    if perm_hdr is not None and path.startswith("/api/placement"):
        perms = {p.strip().lower() for p in perm_hdr.split(",") if p.strip()}
        if "placement" not in perms:
            return JSONResponse(status_code=403, content={"detail": "Placement domain permission required"})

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
    expected = (settings.APP_AUTH_TOKEN or "").strip()
    if not expected:
        return {"auth_required": False, "authenticated": True}
    cookie_tok = (request.cookies.get("chronos_session") or "").strip()
    return {
        "auth_required": True,
        "authenticated": bool(cookie_tok and hmac.compare_digest(cookie_tok, expected)),
    }


@app.post("/api/auth/login")
def auth_login(payload: _LoginRequest):
    expected = (settings.APP_AUTH_TOKEN or "").strip()
    if not expected:
        return {"authenticated": True, "auth_required": False}
    if not hmac.compare_digest(payload.token.strip(), expected):
        return JSONResponse(status_code=401, content={"detail": "Invalid access token"})
    resp = JSONResponse(content={"authenticated": True, "auth_required": True})
    resp.set_cookie(
        key="chronos_session",
        value=expected,
        httponly=True,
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
