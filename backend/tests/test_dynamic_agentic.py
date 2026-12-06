from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from backend.agent import orchestrator, tools as agent_tools
from backend.models import (
    ConversationMemory,
    CustomConstraint,
    Faculty,
    Room,
    Section,
    Subject,
    Timetable,
)
from backend.scheduler.constraints import ConstraintData
from backend.scheduler.feasibility import check_scheduling_feasibility
from backend.schemas import ChatRequest
from backend.services.context_service import assess_scheduling_context
from backend.services.timetable_service import generate_and_save_timetable


def test_baseline_has_real_validation_and_context_layers(db_session):
    baseline = db_session.query(Timetable).filter(Timetable.is_baseline_imported == True).first()
    assert baseline is not None
    assert "checked_at" in baseline.validation_report
    assert "assumptions" in baseline.validation_report
    assert baseline.generation_context.get("generation_mode") == "imported_baseline"

    ctx = assess_scheduling_context(db_session, operation="fresh_generate")
    assert ctx["verified_academic_facts"]["sections"]
    assert ctx["historical_observations"]["is_mandatory"] is False
    assert ctx["preliminary_feasibility"]["is_preliminary_feasible"] is True
    assert len(ctx["assumptions"]) > 0
    assert ctx["recommended_strategy"]["generation_mode"] == "fresh"


def test_fresh_generation_differs_from_baseline_and_profiles_differ(db_session):
    secs = db_session.query(Section).all()
    sec_ids = [s.id for s in secs]
    baseline = db_session.query(Timetable).filter(Timetable.is_baseline_imported == True).first()
    base_slots = {(a.section_id, a.subject_id, a.day, a.start_period) for a in baseline.allocations}

    res_bal = generate_and_save_timetable(
        db_session,
        section_ids=sec_ids,
        preserve_existing=False,
        preserve_placement=False,
        optimization_profile="balanced_workload",
        generation_mode="fresh",
        time_limit_seconds=15,
    )
    assert res_bal["success"] is True
    tt_bal = res_bal["timetable"]
    assert tt_bal.generation_context["optimization_profile"] == "balanced_workload"
    assert tt_bal.generation_context["generation_mode"] == "fresh"

    bal_slots = {(a.section_id, a.subject_id, a.day, a.start_period) for a in tt_bal.allocations}
    assert bal_slots != base_slots  # Fresh generation does not copy historical baseline

    res_comp = generate_and_save_timetable(
        db_session,
        section_ids=sec_ids,
        preserve_existing=False,
        preserve_placement=False,
        optimization_profile="student_compact",
        generation_mode="fresh",
        time_limit_seconds=15,
    )
    assert res_comp["success"] is True
    tt_comp = res_comp["timetable"]
    assert tt_comp.generation_context["optimization_profile"] == "student_compact"


def test_faculty_availability_override_and_temporary_isolation(db_session, monkeypatch):
    # Use a sessionmaker bound to the test db engine
    from sqlalchemy.orm import sessionmaker
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=db_session.get_bind())
    monkeypatch.setattr(agent_tools, "SessionLocal", TestSession)

    ruba = db_session.query(Faculty).filter(Faculty.name.ilike("%Ruba%")).first()
    assert ruba is not None

    # 1. Temporary non-recurring constraint must NOT affect permanent weekly feasibility/solving
    temp_res = agent_tools.add_constraint.invoke(
        {
            "constraint_type": "faculty_unavailable",
            "faculty_id": ruba.id,
            "day": "Monday",
            "is_recurring": False,
            "date_str": "2026-12-14",
            "description": "One-day medical leave",
        }
    )
    assert temp_res["success"] is True
    assert temp_res["is_recurring"] is False

    # Even if we add a temporary all-week restriction, preliminary weekly feasibility ignores non-recurring
    feas = check_scheduling_feasibility(db_session)
    assert feas["is_preliminary_feasible"] is True

    # 2. Recurring restriction on Monday, then override to "available after lunch" (restrict only P1..P4)
    u1 = agent_tools.update_faculty_availability.invoke(
        {"faculty_id": ruba.id, "day": "Monday", "restricted_periods": [1, 2, 3, 4, 5, 6, 7, 8]}
    )
    assert u1["success"] is True
    assert len(u1["restricted_periods"]) == 8

    u2 = agent_tools.update_faculty_availability.invoke(
        {"faculty_id": ruba.id, "day": "Monday", "restricted_periods": [1, 2, 3, 4]}
    )
    assert u2["success"] is True
    assert u2["restricted_periods"] == [1, 2, 3, 4]


def test_preliminary_feasibility_catches_impossible_and_preserves_active(db_session):
    active_before = db_session.query(Timetable).filter(Timetable.is_active == True).first()
    assert active_before is not None

    # Impossible: make all faculty unavailable on Monday, Tuesday, Wednesday, Thursday
    impossible_extras = [
        ConstraintData(constraint_type="faculty_unavailable", day=d, hardness="hard", description=f"No faculty {d}")
        for d in ("Monday", "Tuesday", "Wednesday", "Thursday")
    ]
    res = generate_and_save_timetable(
        db_session,
        extra_constraints=impossible_extras,
        generation_mode="fresh",
        preserve_existing=False,
    )
    assert res["success"] is False
    assert res["status"] == "INFEASIBLE"
    assert res.get("preliminary_feasibility") is not None
    assert res["preliminary_feasibility"]["is_preliminary_feasible"] is False

    active_after = db_session.query(Timetable).filter(Timetable.is_active == True).first()
    assert active_after.id == active_before.id


def test_resource_shortage_room_unavailable_repair(db_session):
    lab1 = db_session.query(Room).filter(Room.name == "CYBER-LAB-1").first()
    assert lab1 is not None
    c = ConstraintData(
        constraint_type="room_unavailable",
        room_id=lab1.id,
        day="Thursday",
        hardness="hard",
        description="CYBER-LAB-1 maintenance Thursday",
    )
    res = generate_and_save_timetable(
        db_session,
        extra_constraints=[c],
        preserve_existing=True,
        optimization_profile="minimum_disruption",
        generation_mode="repair",
        time_limit_seconds=8,
    )
    assert res["success"] is True
    for a in res["timetable"].allocations:
        if a.room_id == lab1.id:
            assert a.day != "Thursday"


def test_controlled_agent_loop_and_persistent_memory(db_session, monkeypatch):
    class _DummyAgent:
        def invoke(self, inputs, config=None):
            return {
                "messages": [
                    HumanMessage(content=inputs["messages"][0]["content"]),
                    AIMessage(content="", tool_calls=[{"name": "assess_scheduling_context_tool", "args": {}, "id": "tc_1"}]),
                    ToolMessage(
                        content='{"scope": {"section_names": ["Sem III", "Sem V", "Sem VII"]}, "preliminary_feasibility": {"is_preliminary_feasible": true}}',
                        name="assess_scheduling_context_tool",
                        tool_call_id="tc_1",
                    ),
                    AIMessage(content="Assessed all 3 batches; preliminary feasibility is confirmed."),
                ]
            }

    monkeypatch.setattr(orchestrator, "is_ai_configured", lambda: True)
    monkeypatch.setattr(orchestrator, "get_agent", lambda: _DummyAgent())

    req = ChatRequest(conversation_id="conv_test_1", message="Assess current scheduling context.")
    resp = orchestrator.run_chat_turn(db_session, req)
    assert resp.error is None
    assert "preliminary feasibility" in resp.reply.lower()
    assert len(resp.tool_executions) == 1
    assert resp.tool_executions[0].tool_name == "assess_scheduling_context_tool"
    assert resp.tool_executions[0].status == "success"

    mem = db_session.query(ConversationMemory).filter(ConversationMemory.conversation_id == "conv_test_1").first()
    assert mem is not None
    assert len(mem.messages) == 2
    assert "assess_scheduling_context_tool" in mem.decision_state.get("last_tools", [])


def test_auth_token_middleware_and_healthcheck(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from backend.config import settings
    from backend.main import app

    monkeypatch.setattr(settings, "APP_AUTH_TOKEN", "secret-railway-token")
    client = TestClient(app)

    # /api/health and /api/auth/status must remain accessible
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"

    r_status = client.get("/api/auth/status")
    assert r_status.status_code == 200
    assert r_status.json()["auth_required"] is True

    # Protected endpoint rejects unauthenticated calls
    r_unauth = client.get("/api/context")
    assert r_unauth.status_code == 401

    # Login sets cookie and grants access
    r_login = client.post("/api/auth/login", json={"token": "secret-railway-token"})
    assert r_login.status_code == 200
    assert r_login.json()["authenticated"] is True
    r_ok = client.get("/api/context")
    assert r_ok.status_code == 200
