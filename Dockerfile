# Stage 1: Build React production bundle
FROM node:20-alpine AS frontend-builder
WORKDIR /app/frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY frontend/ ./
RUN npm run build

# Stage 2: Python FastAPI + OR-Tools + LangChain single-service runtime
FROM python:3.12-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MALLOC_ARENA_MAX=2 \
    SOLVER_NUM_WORKERS=4 \
    SOLVER_TIME_LIMIT_SECONDS=20 \
    AGENT_MAX_ITERATIONS=12 \
    AGENT_MAX_HISTORY_MESSAGES=12 \
    PORT=8000

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/ ./backend/
COPY ["ODD SEM  26-27 WORKLOAD.xlsx", "./ODD SEM  26-27 WORKLOAD.xlsx"]
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

# Ensure default persistent data directory exists for Railway volume mount
RUN mkdir -p /data

EXPOSE 8000

CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --no-access-log"]
