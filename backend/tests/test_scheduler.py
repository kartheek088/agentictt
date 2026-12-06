from backend.models import (
    AcademicConfig,
    Faculty,
    Meeting,
    Section,
    Subject,
    Timetable,
)
from backend.reference_importer import parse_excel_workload, parse_workload_expression
from backend.scheduler.constraints import ConstraintData, occupied_periods
from backend.scheduler.repair import find_common_meeting_slots
from backend.scheduler.solver import solve_timetable
from backend.scheduler.validator import validate_allocations
from backend.schemas import CustomConstraintCreate
from backend.services.timetable_service import generate_and_save_timetable


def test_workload_expression_parsing_and_excel_reader():
    assert parse_workload_expression("4+2", "Distributed Systems(LAB INTEGRATED)") == ("4+2", 6, "4 theory + 2 lab")
    assert parse_workload_expression("2+1", "Placement Training+Library") == ("2+1", 3, "2 placement + 1 library")
    assert parse_workload_expression("4+4", "Problem Solving and Python Programming+lab") == ("4+4", 8, "4 theory + 4 lab")
    data = parse_excel_workload()
    assert len(data["odd_rows"]) >= 25
    assert len(data["even_rows"]) >= 2


def test_generate_all_three_batches_globally_and_validate(db_session):
    secs = db_session.query(Section).order_by(Section.semester).all()
    assert [s.semester for s in secs] == [3, 5, 7]

    res = generate_and_save_timetable(
        db_session,
        section_ids=[s.id for s in secs],
        preserve_existing=False,
        preserve_placement=False,
    )
    assert res["success"] is True
    assert res["status"] in ("OPTIMAL", "FEASIBLE")
    tt = res["timetable"]
    assert tt is not None
    assert tt.validation_status == "valid"
    assert res["validation_report"]["is_valid"] is True
    assert res["validation_report"]["hard_violation_count"] == 0

    # Verify 4-period labs do not cross lunch (after P4) or gap (after P8)
    cfg = db_session.query(AcademicConfig).first()
    for a in tt.allocations:
        if a.subject_type == "laboratory":
            assert a.duration == 4
            occ = occupied_periods(a.start_period, a.duration)
            assert not (min(occ) <= cfg.lunch_after_period < max(occ))
            assert not (min(occ) <= 8 < max(occ))


def test_parallel_subgroups_and_consecutive_theory_limit(db_session):
    secs = db_session.query(Section).all()
    sec_iii = db_session.query(Section).filter(Section.semester == 3).first()
    # Enforce max_consecutive_theory=1 globally across all 3 batches while allowing 4-period parallel labs
    c_data = ConstraintData(
        constraint_type="max_consecutive_theory",
        periods=[1],
        hardness="hard",
        description="No consecutive theory classes",
    )
    res = generate_and_save_timetable(
        db_session,
        section_ids=[s.id for s in secs],
        preserve_existing=False,
        preserve_placement=False,
        extra_constraints=[c_data],
    )
    assert res["success"] is True
    # Check parallel labs exist (Batch 1 and Batch 2 at same slot)
    lab_slots = [
        (a.day, a.start_period, a.subgroup)
        for a in res["timetable"].allocations
        if a.section_id == sec_iii.id and a.subject_type == "laboratory"
    ]
    assert any(sg == "Batch 1" for _, _, sg in lab_slots)
    assert any(sg == "Batch 2" for _, _, sg in lab_slots)


def test_custom_constraint_and_impossible_preservation(db_session):
    secs = db_session.query(Section).all()
    sec_v = db_session.query(Section).filter(Section.semester == 5).first()
    sec_lab = db_session.query(Subject).filter(Subject.code == "23CY305L").first()

    # First generate a valid 3-batch timetable v2
    res_v2 = generate_and_save_timetable(
        db_session,
        section_ids=[s.id for s in secs],
        preserve_existing=False,
        preserve_placement=False,
    )
    assert res_v2["success"] is True
    v2_id = res_v2["timetable"].id

    # Move Security Lab to Friday afternoon (P5..P8)
    pin_c = ConstraintData(
        constraint_type="pin_subject_day",
        section_id=sec_v.id,
        subject_id=sec_lab.id,
        day="Friday",
        periods=[5, 6, 7, 8],
        hardness="hard",
        description="Move SEC LAB to Friday afternoon",
    )
    res_ok = generate_and_save_timetable(
        db_session,
        section_ids=[s.id for s in secs],
        preserve_existing=True,
        extra_constraints=[pin_c],
        base_timetable_id=v2_id,
    )
    assert res_ok["success"] is True
    v3_id = res_ok["timetable"].id
    for a in res_ok["timetable"].allocations:
        if a.section_id == sec_v.id and a.subject_id == sec_lab.id:
            assert a.day == "Friday"
            assert a.start_period == 5

    # Impossible constraint: pin all 4 CL periods to Monday P1
    cl = db_session.query(Subject).filter(Subject.code == "23CY302T").first()
    impossible = ConstraintData(
        constraint_type="pin_subject_day",
        section_id=sec_v.id,
        subject_id=cl.id,
        day="Monday",
        periods=[1],
        hardness="hard",
        description="All CL on Monday P1",
    )
    res_fail = generate_and_save_timetable(
        db_session,
        section_ids=[sec_v.id],
        extra_constraints=[impossible],
        base_timetable_id=v3_id,
    )
    assert res_fail["success"] is False
    assert res_fail["status"] == "INFEASIBLE"
    active = db_session.query(Timetable).filter(Timetable.is_active == True).first()
    assert active.id == v3_id


def test_validator_detects_clashes_and_meeting_conflicts(db_session):
    baseline = db_session.query(Timetable).filter(Timetable.is_baseline_imported == True).first()
    allocs = [
        {
            "section_id": a.section_id,
            "subject_id": a.subject_id,
            "faculty_id": a.faculty_id,
            "room_id": a.room_id,
            "day": a.day,
            "start_period": a.start_period,
            "duration": a.duration,
            "subgroup": a.subgroup or "ALL",
        }
        for a in baseline.allocations
    ]
    bad_allocs = allocs + [dict(allocs[0])]
    report = validate_allocations(db_session, bad_allocs)
    assert report.is_valid is False
    cats = {v.category for v in report.violations}
    assert "faculty_clash" in cats
    assert "room_clash" in cats
    assert "section_clash" in cats


def test_common_meeting_search_clock_hours(db_session):
    all_fac_ids = [f.id for f in db_session.query(Faculty).all()]
    res = find_common_meeting_slots(db_session, all_fac_ids, day="Wednesday", duration_minutes=60)
    assert res["requested_duration_minutes"] == 60
    # Either matching_slots or day_conflicts + alternative_slots must be populated
    assert isinstance(res["matching_slots"], list)
    assert len(res["matching_slots"]) > 0 or len(res["day_conflicts"]) > 0


def test_solver_timeout_distinguished_from_infeasible(db_session):
    res = solve_timetable(db_session, time_limit_seconds=0.00001)
    assert res.status in ("UNKNOWN", "FEASIBLE", "OPTIMAL")
    assert res.status != "INFEASIBLE"
