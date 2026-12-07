# Chronos Academic — Multi-Agent Timetable & Placement Intelligence System

An integrated institutional multi-agent assistant powered by a **Central Supervisor Orchestrator**, an independent **Timetable Agent** (**Google OR-Tools CP-SAT**), an independent **Placement Intelligence Agent**, **LangChain (`create_agent`)**, **OpenRouter / Google Gemini**, **FastAPI**, **independent SQLite databases**, and **React + TypeScript + Tailwind CSS**.

## Architecture

```text
User → Unified Assistant / Dedicated Workspaces (React + TypeScript)
     → FastAPI + Fail-Closed Auth & Server-Derived Domain Permissions
     → Central Orchestrator (backend/orchestrator/) [Auto | Timetable | Placement]
          ├── Timetable Agent (backend/agent/ + backend/scheduler/)
          │      └── Timetable DB (/data/timetable.db or backend/timetable.db)
          └── Placement Agent (backend/placement/)
                 └── Placement DB (/data/placement.db or backend/placement.db)
                 └── Document Storage (/data/placement_docs/)
```

- **Central Orchestrator (`backend/orchestrator/`)**: Maintains an `AgentRegistry` (`timetable`, `placement`), routes `auto`, `timetable`, and `placement` modes using structured intent interpretation and capability matching, enforces server-derived domain permissions, asks focused clarifications on ambiguous requests, and supports bounded cross-domain queries without sharing raw domain databases.
- **Timetable Agent (`backend/agent/`, `backend/scheduler/`)**: Solves all three CSE(Cyber Security) batches globally via OR-Tools CP-SAT, enforces faculty availability, workload limits, consecutive theory limits, meetings, and custom constraints, and validates every version deterministically before saving.
- **Placement Agent (`backend/placement/`)**: Manages canonical student profiles (`register_number` unique), idempotent Excel/CSV imports with preview/confirm, conflict detection, SHA-256 versioned resume/document parsing (PDF/DOCX/TXT/MD), GitHub repository + README evidence inspection, authorized LinkedIn attachments, unstructured JD/WhatsApp/email/screenshot communication analysis, multi-offer & package-upgrade policy evaluation, independent validation, and formula-safe Excel (single/multi-sheet) & CSV exports.
- **Independent Databases**: Timetable data (`backend/database.py`) and Placement data (`backend/placement/database.py`) use separate SQLAlchemy engines, schemas, and migrations with a path-collision guard. A Placement DB degradation does not disable Timetable functionality.

## Authentication & Authorization

- **Production fail-closed**: When `ENVIRONMENT=production` or `RAILWAY_ENVIRONMENT` is set, at least one access token (`APP_AUTH_TOKEN`, `TIMETABLE_AUTH_TOKEN`, or `PLACEMENT_AUTH_TOKEN`) must be configured; otherwise `/api/*` returns `503`.
- **Server-derived permissions**: Client-supplied permission headers are never trusted. `APP_AUTH_TOKEN` grants `["timetable", "placement"]`; `TIMETABLE_AUTH_TOKEN` grants `["timetable"]`; `PLACEMENT_AUTH_TOKEN` grants `["placement"]`.
- **Session ownership**: Placement and orchestrator `session_id` contexts are bound to the authenticated user's server-derived `user_scope`.
- **In-memory LangChain checkpoints**: `InMemorySaver` checkpoints do not survive container restarts; persistent decision/context state is stored in SQLite (`conversation_memory` and `placement_contexts`).

## Environment Variables

See [.env.example](file:///home/kartheek/agentictt/.env.example) for all supported variables:
- `LLM_PROVIDER`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `GOOGLE_API_KEY`, `GEMINI_MODEL`
- `DATABASE_PATH` (Timetable SQLite path), `RAILWAY_VOLUME_MOUNT_PATH` (e.g. `/data` on Railway)
- `PLACEMENT_DATABASE_URL`, `PLACEMENT_DATABASE_PATH`, `PLACEMENT_DOCUMENT_STORAGE_PATH`, `PLACEMENT_AGENT_ENABLED`
- `APP_AUTH_TOKEN`, `TIMETABLE_AUTH_TOKEN`, `PLACEMENT_AUTH_TOKEN`, `ENVIRONMENT`, `ALLOW_UNAUTHENTICATED_LOCAL`
- `SOLVER_TIME_LIMIT_SECONDS`, `SOLVER_NUM_WORKERS`, `AGENT_MAX_ITERATIONS`, `RATE_LIMIT_PER_MINUTE`

## Local Setup & Startup

```bash
cp .env.example .env
# Edit .env with your API key (OPENROUTER_API_KEY or GOOGLE_API_KEY)
chmod +x start.sh
./start.sh
```

Open `http://127.0.0.1:5173`.

## Running Tests & Build

```bash
backend/.venv/bin/python -m pytest backend/tests -v
cd frontend && npm run build
```

## Railway Deployment

Single-service Docker deployment ([Dockerfile](file:///home/kartheek/agentictt/Dockerfile), [railway.toml](file:///home/kartheek/agentictt/railway.toml)) with a persistent volume mounted at `/data`:
- Timetable DB: `/data/timetable.db`
- Placement DB: `/data/placement.db`
- Placement Documents: `/data/placement_docs/`
- Health check: `GET /api/health` (reports `database`, `placement_database`, `orchestrator_available`, and `ai_available` without exposing secrets).

## Known Limitations

- LinkedIn live scraping is intentionally disabled; only authorized URLs or faculty/student-submitted profile text are supported.
- Screenshot OCR requires a configured vision-capable LLM key (`OPENROUTER_API_KEY` or `GOOGLE_API_KEY`).
- In-memory LangGraph checkpoints reset on server restart (structured `PlacementContext` and `ConversationMemory` remain persisted in SQLite).
