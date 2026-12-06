from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from backend.database import Base, get_db
from backend.main import app
from backend.seed import seed_database
from backend.agent import tools as agent_tools


def _make_test_client(tmp_path):
    db_file = tmp_path / "api_test.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSessionLocal()
    seed_database(db)
    db.close()

    def override_get_db():
        s = TestingSessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app), TestingSessionLocal, engine


def test_api_endpoints_and_college_export(tmp_path):
    client, _SessionLocal, engine = _make_test_client(tmp_path)
    try:
        r = client.get("/api/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

        r = client.get("/api/dashboard")
        assert r.status_code == 200
        dash = r.json()
        assert dash["sections_count"] == 3
        assert dash["faculty_count"] == 16
        assert dash["subjects_count"] == 31
        assert dash["discrepancies_count"] == 7

        r = client.get("/api/discrepancies")
        assert r.status_code == 200
        assert len(r.json()) == 7

        r = client.get("/api/reference/workload-preview")
        assert r.status_code == 200
        assert r.json()["odd_count"] >= 25
        assert r.json()["even_count"] >= 2

        r = client.get("/api/meetings/conflicts")
        assert r.status_code == 200
        assert "conflict_count" in r.json()

        r = client.get("/api/faculty/workload")
        assert r.status_code == 200
        assert len(r.json()) == 16

        # Generate across all 3 batches
        r = client.post(
            "/api/timetables/generate",
            json={"preserve_existing": False, "preserve_placement": False, "notes": "API 3-batch test"},
        )
        assert r.status_code == 200
        tt_id = r.json()["timetable"]["id"]

        r = client.post(f"/api/timetables/{tt_id}/validate")
        assert r.status_code == 200
        assert r.json()["is_valid"] is True

        r = client.get(f"/api/timetables/{tt_id}/export")
        assert r.status_code == 200
        assert "spreadsheetml" in r.headers["content-type"]
        assert len(r.content) > 3000

        # Per-class export
        r_cls = client.get(f"/api/timetables/{tt_id}/export?section_id=1")
        assert r_cls.status_code == 200
        assert "spreadsheetml" in r_cls.headers["content-type"]
        assert len(r_cls.content) > 2000
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_extended_agent_tools(tmp_path, monkeypatch):
    _client, TestingSessionLocal, engine = _make_test_client(tmp_path)
    monkeypatch.setattr(agent_tools, "SessionLocal", TestingSessionLocal)
    try:
        ctx = agent_tools.get_college_context.invoke({})
        assert len(ctx["sections"]) == 3
        assert ctx["baseline_timetable_id"] is not None

        # Show Mrs. Ruba's complete faculty timetable across all semesters
        ruba_tt = agent_tools.get_faculty_timetable.invoke({"faculty_name": "Ruba"})
        assert ruba_tt["found"] is True
        assert ruba_tt["total_periods"] > 0

        # Faculty workload & policy update
        pramila = agent_tools.get_faculty.invoke({"name_filter": "Pramila"})["faculty"][0]
        pol = agent_tools.configure_faculty_policy.invoke(
            {"faculty_id": pramila["id"], "max_periods_per_day": 4}
        )
        assert pol["success"] is True
        assert pol["max_periods_per_day"] == 4

        # Analyze consecutive classes
        consec = agent_tools.analyze_consecutive_classes.invoke({})
        assert "flagged_faculty" in consec

        # Discrepancies
        disc = agent_tools.get_data_discrepancies.invoke({})
        assert disc["count"] == 7

        # Meeting common-slot search & creation/cancellation
        slots = agent_tools.find_common_meeting_slots_tool.invoke({"day": "Wednesday", "duration_minutes": 60})
        assert "matching_slots" in slots

        mt = agent_tools.create_meeting.invoke(
            {"title": "HOD Review", "day": "Monday", "start_period": 1, "duration_periods": 1, "duration_minutes": 50}
        )
        assert mt["success"] is True
        assert "conflicts_with_active_timetable" in mt
        assert mt["requires_timetable_regeneration"] is True
        cancel = agent_tools.cancel_meeting.invoke({"meeting_id": mt["meeting_id"]})
        assert cancel["success"] is True

        # Generate & Compare with baseline
        gen = agent_tools.generate_timetable.invoke({"preserve_existing": False, "preserve_placement": False})
        assert gen["success"] is True
        diff = agent_tools.compare_timetables.invoke(
            {"current_timetable_id": gen["timetable_id"], "previous_timetable_id": ctx["baseline_timetable_id"]}
        )
        assert diff["previous_version"] == 1
        assert diff["current_version"] == 2

        # Export (all classes & specific class)
        exp = agent_tools.export_timetable.invoke({})
        assert exp["success"] is True
        exp_cls = agent_tools.export_timetable.invoke({"section_name": "Sem V"})
        assert exp_cls["success"] is True
        assert "section_id=" in exp_cls["download_url"]
    finally:
        engine.dispose()
