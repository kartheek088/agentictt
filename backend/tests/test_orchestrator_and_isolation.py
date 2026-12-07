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

    # 7. False cross-domain prevention: "Find a free slot for placement training" -> timetable only
    r_slot = orchestrate_chat(
        timetable_db=tt_db,
        session_id="test-orch-slot",
        message="Find a free slot for placement training",
        mode="auto",
    )
    assert r_slot["handled_by_agent"] == "timetable"


def test_fail_closed_auth_forged_headers_and_cross_user_session(orch_client, monkeypatch):
    c, _tt_db, _pl_db = orch_client

    # 1. Fail-closed production when no tokens are configured
    monkeypatch.setattr("backend.config.settings.ENVIRONMENT", "production")
    monkeypatch.setattr("backend.config.settings.APP_AUTH_TOKEN", "")
    monkeypatch.setattr("backend.config.settings.TIMETABLE_AUTH_TOKEN", "")
    monkeypatch.setattr("backend.config.settings.PLACEMENT_AUTH_TOKEN", "")
    assert c.get("/api/placement/overview").status_code == 503
    assert c.get("/api/timetables").status_code == 503

    # 2. Configure domain-scoped tokens
    monkeypatch.setattr("backend.config.settings.APP_AUTH_TOKEN", "admin-secret-123")
    monkeypatch.setattr("backend.config.settings.TIMETABLE_AUTH_TOKEN", "tt-only-123")
    monkeypatch.setattr("backend.config.settings.PLACEMENT_AUTH_TOKEN", "pl-only-123")

    # Unauthenticated request -> 401
    assert c.get("/api/placement/overview").status_code == 401

    # Forged X-Agent-Permissions header cannot grant placement access to timetable-only token!
    r_forged = c.get(
        "/api/placement/overview",
        headers={"Authorization": "Bearer tt-only-123", "X-Agent-Permissions": "timetable,placement"},
    )
    assert r_forged.status_code == 403

    r_orch_forged = c.post(
        "/api/orchestrator/chat",
        headers={"Authorization": "Bearer tt-only-123", "X-Agent-Permissions": "timetable,placement"},
        json={"session_id": "forged-1", "message": "Show students with CGPA >= 8", "mode": "auto"},
    )
    assert r_orch_forged.status_code == 200
    assert r_orch_forged.json()["error"] == "unauthorized:placement"

    # Placement-only token can access placement, blocked from timetable
    assert c.get("/api/placement/overview", headers={"Authorization": "Bearer pl-only-123"}).status_code == 200
    assert c.get("/api/timetables", headers={"Authorization": "Bearer pl-only-123"}).status_code == 403

    # 3. Cross-user session isolation: admin creates session, placement-only user tries to access/reset it -> 403
    r_sess_a = c.get(
        "/api/placement/context?session_id=guessed-sess-99",
        headers={"Authorization": "Bearer admin-secret-123"},
    )
    assert r_sess_a.status_code == 200
    r_sess_b = c.get(
        "/api/placement/context?session_id=guessed-sess-99",
        headers={"Authorization": "Bearer pl-only-123"},
    )
    assert r_sess_b.status_code == 403
    r_reset_b = c.post(
        "/api/placement/context/reset?session_id=guessed-sess-99",
        headers={"Authorization": "Bearer pl-only-123"},
    )
    assert r_reset_b.status_code == 403


def test_duplicate_database_path_guard(monkeypatch):
    from backend.config import settings
    from backend.placement.database import verify_independent_database_paths

    monkeypatch.setattr(settings, "PLACEMENT_DATABASE_URL", settings.database_url)
    with pytest.raises(RuntimeError, match="independent"):
        verify_independent_database_paths()


def test_token_rotation_invalidates_old_session_and_preserves_placement_context(orch_client, monkeypatch):
    c, _tt_db, _pl_db = orch_client
    from backend.main import _LOGIN_FAIL_BUCKETS
    _LOGIN_FAIL_BUCKETS.clear()

    monkeypatch.setattr("backend.config.settings.ENVIRONMENT", "production")
    monkeypatch.setattr("backend.config.settings.APP_AUTH_TOKEN", "old-passphrase-1")
    monkeypatch.setattr("backend.config.settings.TIMETABLE_AUTH_TOKEN", "")
    monkeypatch.setattr("backend.config.settings.PLACEMENT_AUTH_TOKEN", "")

    # 1. Brute-force login rate limit (5 failed attempts -> 429 on 6th)
    for _ in range(5):
        r_bad = c.post("/api/auth/login", json={"token": "wrong-pass"})
        assert r_bad.status_code == 401
    r_rl = c.post("/api/auth/login", json={"token": "wrong-pass"})
    assert r_rl.status_code == 429

    # 2. Successful login over HTTPS sets Secure cookie & creates placement context
    _LOGIN_FAIL_BUCKETS.clear()
    with TestClient(app, base_url="https://testserver") as https_c:
        r_ok = https_c.post("/api/auth/login", json={"token": "old-passphrase-1"})
        assert r_ok.status_code == 200
        r_ctx1 = https_c.get("/api/placement/context?session_id=rot-sess-1")
        assert r_ctx1.status_code == 200

        # 3. Rotate APP_AUTH_TOKEN -> old cookie is immediately invalidated (401)
        monkeypatch.setattr("backend.config.settings.APP_AUTH_TOKEN", "new-strong-passphrase-2")
        assert https_c.get("/api/placement/context?session_id=rot-sess-1").status_code == 401

        # 4. Re-login with new token -> previous PlacementContext remains accessible (no false 403!)
        r_ok2 = https_c.post("/api/auth/login", json={"token": "new-strong-passphrase-2"})
        assert r_ok2.status_code == 200
        r_ctx2 = https_c.get("/api/placement/context?session_id=rot-sess-1")
        assert r_ctx2.status_code == 200

        # 5. Logout clears session
        assert https_c.post("/api/auth/logout").status_code == 200
        assert https_c.get("/api/placement/context?session_id=rot-sess-1").status_code == 401


def test_p0_placement_tool_threadpool_session_ownership(orch_client, monkeypatch):
    """Regression test for P0: LangGraph ToolNode threadpool must preserve authenticated owner_scope."""
    from concurrent.futures import ThreadPoolExecutor
    from backend.placement.tools import inspect_placement_context, query_students_structured

    c, _tt_db, _pl_db = orch_client
    monkeypatch.setattr("backend.config.settings.ENVIRONMENT", "production")
    monkeypatch.setattr("backend.config.settings.APP_AUTH_TOKEN", "prod-tok-xyz")

    # Authenticate and initialize session via HTTP
    r_ctx = c.get(
        "/api/placement/context?session_id=orch-p0-reg",
        headers={"Authorization": "Bearer prod-tok-xyz"},
    )
    assert r_ctx.status_code == 200

    # Derive the exact server-side owner_scope
    from backend.main import _resolve_token_identity
    _, owner_scope = _resolve_token_identity("prod-tok-xyz")

    # Simulate LangGraph ToolNode executing inside a fresh ThreadPoolExecutor worker thread
    cfg = {
        "configurable": {
            "placement_session_id": "orch-p0-reg",
            "placement_owner_scope": owner_scope,
            "placement_allow_synthetic": False,
        }
    }
    with ThreadPoolExecutor(max_workers=2) as ex:
        res1 = ex.submit(inspect_placement_context.invoke, {}, config=cfg).result()
        assert res1["session_id"] == "orch-p0-reg"
        res2 = ex.submit(query_students_structured.invoke, {}, config=cfg).result()
        assert res2["matched_count"] == 0

    # Also test full run_placement_chat_turn post-invoke context refresh with authenticated owner_scope
    from langchain.agents import create_agent
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage
    from backend.placement.agent import run_placement_chat_turn
    from backend.placement.tools import PLACEMENT_AGENT_TOOLS

    class FakeToolLLM(GenericFakeChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    fake_agent = create_agent(
        model=FakeToolLLM(messages=iter([
            AIMessage(content="", tool_calls=[{"name": "inspect_placement_context", "args": {}, "id": "c1"}]),
            AIMessage(content="Checked placement context."),
        ])),
        tools=PLACEMENT_AGENT_TOOLS,
    )
    monkeypatch.setattr("backend.placement.agent.get_placement_agent", lambda: fake_agent)
    monkeypatch.setattr("backend.config.settings.OPENROUTER_API_KEY", "dummy-key-for-test")
    turn_res = run_placement_chat_turn(
        _pl_db,
        session_id="orch-p0-e2e",
        message="Inspect context",
        owner_scope=owner_scope,
    )
    assert turn_res["reply"] == "Checked placement context."
    assert turn_res.get("error") is None


def test_placement_degraded_does_not_break_timetable(orch_client, monkeypatch):
    c, _tt_db, _pl_db = orch_client
    monkeypatch.setattr("backend.placement.database.check_placement_db_health", lambda: "unavailable")
    h = c.get("/api/health").json()
    assert h["database"] == "connected"
    assert h["placement_database"] == "unavailable"
    assert h["orchestrator_available"] is True

    # Timetable API remains 100% operational
    assert c.get("/api/timetables").status_code == 200
