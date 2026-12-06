#!/usr/bin/env bash
set -e

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

if [ ! -d "backend/.venv" ]; then
  echo "Creating Python virtual environment..."
  python3 -m venv backend/.venv
  backend/.venv/bin/pip install -r backend/requirements.txt
fi

if [ ! -d "frontend/node_modules" ]; then
  echo "Installing frontend dependencies..."
  (cd frontend && npm install)
fi

if [ ! -f ".env" ] && [ -f ".env.example" ]; then
  echo "No .env found; copying .env.example to .env (add GOOGLE_API_KEY to enable Gemini AI)."
  cp .env.example .env
fi

echo "Starting FastAPI backend on http://127.0.0.1:8008 ..."
backend/.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8008 &
BACKEND_PID=$!

echo "Starting Vite frontend on http://localhost:5173 ..."
(cd frontend && npm run dev -- --host 127.0.0.1 --port 5173) &
FRONTEND_PID=$!

cleanup() {
  echo "Stopping servers..."
  kill $BACKEND_PID $FRONTEND_PID 2>/dev/null || true
}
trap cleanup EXIT INT TERM

wait $BACKEND_PID $FRONTEND_PID
