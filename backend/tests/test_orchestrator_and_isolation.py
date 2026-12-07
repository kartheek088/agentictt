import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from backend.database import get_db
from backend.main import app
from backend.orchestrator.router import orchestrate_chat, reset_routing_state
from backend.placement.database import get_placement_db


@pytest.fixture()
def orch_client(db_session, placement_db, monkeypatch):
    def _override_tt():
        try:
            yield db_session
        finally:
            pass

    def _override_pl():
        try:
            yield placement_db
        finally:
            pass

    app.dependency_overrides[get_db] = _override_tt
    app.dependency_overrides[get_placement_db] = _override_pl
    monkeypatch.setattr("backend.orchestrator.router.PlacementSessionLocal", lambda: placement_db)
    monkeypatch.setattr("backend.placement.tools.SessionLocal", lambda: placement_db)
    orig_close = placement_db.close
    monkeypatch.setattr(placement_db, "close", lambda: None)
    with TestClient(app) as c:
        yield c, db_session, placement_db
    monkeypatch.setattr(placement_db, "close", orig_close)
    app.dependency_overrides.clear()


def test_independent_databases_have_disjoint_tables(db_session, placement_db):
    tt_tables = set(inspect(db_session.get_bind()).get_table_names())
    pl_tables = set(inspect(placement_db.get_bind()).get_table_names())

    assert "timetables" in tt_tables
    assert "faculty" in tt_tables
    assert "students" not in tt_tables
    assert "placement_offers" not in tt_tables

    assert "students" in pl_tables
    assert "placement_offers" in pl_tables
    assert "timetables" not in pl_tables
    assert "faculty" not in pl_tables


def test_orchestrator_routing_modes_ambiguity_and_permissions(orch_client, monkeypatch):
    c, tt_db, _pl_db = orch_client
    monkeypatch.setattr("backend.config.settings.OPENROUTER_API_KEY", "")
    monkeypatch.setattr("backend.config.settings.GOOGLE_API_KEY", "")

    # 1. Registry lists both agents
    agents_res = c.get("/api/orchestrator/agents")
    assert agents_res.status_code == 200
    ids = {a["agent_id"] for a in agents_res.json()["agents"]}
    assert ids == {"timetable", "placement"}

    # 2. Auto mode routes timetable request -> Timetable Agent
    r_tt = orchestrate_chat(
        timetable_db=tt_db,
        session_id="test-orch-1",
        message="Generate a timetable for Sem III",
        mode="auto",
    )
    assert r_tt["handled_by_agent"] == "timetable"

    # 3. Auto mode routes placement/company request -> Placement Agent
    r_pl = orchestrate_chat(
        timetable_db=tt_db,
        session_id="test-orch-2",
        message="Find unplaced students with CGPA >= 8.0 and Python skills",
        mode="auto",
    )
    assert r_pl["handled_by_agent"] == "placement"

    # 4. Follow-up preserves active placement context
    r_follow = orchestrate_chat(
        timetable_db=tt_db,
        session_id="test-orch-2",
        message="Only export those",
        mode="auto",
    )
    assert r_follow["handled_by_agent"] == "placement"

    # 5. Ambiguous request asks clarification instead of guessing
    reset_routing_state("test-orch-ambig")
    r_ambig = orchestrate_chat(
        timetable_db=tt_db,
        session_id="test-orch-ambig",
        message="Help me check this",
        mode="auto",
    )
    assert r_ambig["handled_by_agent"] == "orchestrator"
    assert r_ambig["clarification_needed"] is True

    # 6. Explicit mode mismatch explains mismatch and suggests switching
    r_mismatch = orchestrate_chat(
        timetable_db=tt_db,
        session_id="test-orch-3",
        message="Find students eligible for 8 LPA package upgrade",
        mode="timetable",
    )
    assert r_mismatch["clarification_needed"] is True
    assert r_mismatch["suggested_agent"] == "placement"

    # 7. Domain-level permission enforcement
    r_unauth = c.post(
        "/api/orchestrator/chat",
        headers={"X-Agent-Permissions": "timetable"},
        json={"session_id": "perm-1", "message": "Show students with CGPA >= 8", "mode": "auto"},
    )
    assert r_unauth.status_code == 200
    assert r_unauth.json()["error"] == "unauthorized:placement"

    r_pl_api = c.get("/api/placement/overview", headers={"X-Agent-Permissions": "timetable"})
    assert r_pl_api.status_code == 403


def test_placement_degraded_does_not_break_timetable(orch_client, monkeypatch):
    c, _tt_db, _pl_db = orch_client
    monkeypatch.setattr("backend.placement.database.check_placement_db_health", lambda: "unavailable")
    h = c.get("/api/health").json()
    assert h["database"] == "connected"
    assert h["placement_database"] == "unavailable"
    assert h["orchestrator_available"] is True

    # Timetable API remains 100% operational
    assert c.get("/api/timetables").status_code == 200
