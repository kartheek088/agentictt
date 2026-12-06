# Chronos Academic — Agentic AI College Timetable Allocation System

An MVP academic timetable generation, validation, and management system powered by **Google OR-Tools CP-SAT**, **LangChain (`create_agent` + `InMemorySaver`)**, **Google Gemini**, **FastAPI**, **SQLite**, and **React + TypeScript + Tailwind CSS**.

## Architecture

```text
User → React Chatbot & Grid → FastAPI → LangChain Agent (create_agent) → Custom Tools
     → OR-Tools CP-SAT Solver / SQLite → Independent Validator → Timetable Response → Frontend
```

- **LLM & Agent (`backend/agent/`)**: Understands natural-language scheduling requests via OpenRouter (`openrouter/auto`) or Google Gemini (`gemini-2.5-flash`), maintains conversation memory via `InMemorySaver` (note: in-memory checkpoints do not survive backend restarts), and invokes 22 typed backend tools. Never fabricates allocations.
- **Constraint Solver (`backend/scheduler/solver.py`)**: Google OR-Tools CP-SAT model solving all three CSE(Cyber Security) batches (`2025-2029` Sem III 8p/day, `2024-2028` Sem V 8p/day, `2023-2027` Sem VII 10p/day) globally, supporting parallel student subgroups (`Batch 1` / `Batch 2`), 4-period lab blocks spanning short breaks, consecutive theory limits, faculty workload policies, and scheduled meetings.
- **Reference Data & Reconciliation (`backend/reference_importer.py`)**: Imports and normalizes `ODD SEM  26-27 WORKLOAD.xlsx` and the three `UPDATED *-2* ODD TT.pdf` timetables, storing an imported baseline timetable (v1) and a structured `DataDiscrepancy` reconciliation log.
- **Independent Validator (`backend/scheduler/validator.py`)**: Deterministic post-solve verification checking cross-batch clashes, subgroup clashes, consecutive theory limits, workload limits, meeting conflicts, and custom constraints before any timetable version is saved.
- **Frontend (`frontend/`)**: Dark-themed React + TypeScript + Tailwind CSS administrative UI featuring an AI Workspace split panel, 8/10-period weekly timetable grid with Break/Lunch/Gap columns and parallel lab blocks, Faculty Workload view, Meetings & Common-Slot Finder, Data Quality reconciliation view, Constraints manager, and college-format Excel (`.xlsx`) export.

## Setup & Startup

1. **Configure environment**:
   ```bash
   cp .env.example .env
   # Edit .env and set GOOGLE_API_KEY=<your-gemini-api-key>
   ```
   *(If `GOOGLE_API_KEY` is omitted, manual timetable generation, validation, CRUD, and Excel export still work; the AI assistant will clearly report that it is unavailable.)*

2. **Start both servers**:
   ```bash
   chmod +x start.sh
   ./start.sh
   ```
   Or start them manually in two terminals:
   ```bash
   # Terminal 1 (Backend)
   backend/.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8008

   # Terminal 2 (Frontend)
   cd frontend && npm run dev -- --host 127.0.0.1 --port 5173
   ```

3. Open `http://127.0.0.1:5173` in your browser.

## Running Tests

```bash
backend/.venv/bin/python -m pytest backend/tests -v
cd frontend && npm run build
```

## Demonstration Prompts

1. `Generate a timetable for CSE-3A and CSE-3B.`
2. `Do not allocate DBMS on Monday during periods 1 and 2.`
3. `Move that subject to Friday.`
4. `Dr. Kumar is unavailable on Wednesday.`
5. `Allocate all five weekly DBMS periods on Monday during period one.` *(Demonstrates infeasibility rejection)*
6. `Check the timetable for conflicts and export it to Excel.`
