import io
import openpyxl
import pytest
from fastapi.testclient import TestClient

from backend.database import get_db
from backend.main import app
from backend.placement.database import get_placement_db
from backend.placement.models import PlacementPolicy, Student
from backend.placement.engine import evaluate_company_requirement_fit, query_and_evaluate_students
from backend.placement.export_service import export_placement_dataset
from backend.placement.ingestion import confirm_student_import
from backend.placement.intelligence import extract_text_from_image_bytes, parse_company_requirement
from backend.placement.offers import (
    extract_compensation_from_text,
    normalize_offer_ctc_lpa,
    update_offer_status,
    upsert_student_offer,
)


def _csv(headers, rows) -> bytes:
    lines = [",".join(headers)] + [",".join(str(x) for x in r) for r in rows]
    return "\n".join(lines).encode("utf-8")


@pytest.fixture()
def client(db_session, placement_db, monkeypatch):
    def _override_tt_db():
        try:
            yield db_session
        finally:
            pass

    def _override_pl_db():
        try:
            yield placement_db
        finally:
            pass

    app.dependency_overrides[get_db] = _override_tt_db
    app.dependency_overrides[get_placement_db] = _override_pl_db
    monkeypatch.setattr("backend.placement.tools.SessionLocal", lambda: placement_db)
    orig_close = placement_db.close
    monkeypatch.setattr(placement_db, "close", lambda: None)
    with TestClient(app) as c:
        yield c, placement_db
    monkeypatch.setattr(placement_db, "close", orig_close)
    app.dependency_overrides.clear()


def test_multi_offer_upgrade_limits_and_withdrawn_policy(placement_db):
    db_session = placement_db
    confirm_student_import(
        db_session,
        "students.csv",
        _csv(
            ["Reg No", "Name", "CGPA", "Standing Arrears", "Status"],
            [
                ["21CS501", "Unplaced Student", "8.2", "0", "unplaced"],
                ["21CS502", "Single Offer 4.5", "8.4", "0", "unplaced"],
                ["21CS503", "Multi Offer 4.5 & 7.0", "8.6", "0", "unplaced"],
                ["21CS504", "Revoked Offer", "8.5", "0", "unplaced"],
            ],
        ),
    )
    s2 = db_session.query(Student).filter(Student.register_number == "21CS502").first()
    s3 = db_session.query(Student).filter(Student.register_number == "21CS503").first()
    s4 = db_session.query(Student).filter(Student.register_number == "21CS504").first()

    # Record offers + verify idempotency (duplicate ingestion does not duplicate offers)
    _, c1 = upsert_student_offer(db_session, s2, company_name="AlphaCorp", job_role="SDE", total_annual_ctc=4.5, offer_status="accepted")
    _, c1_dup = upsert_student_offer(db_session, s2, company_name="AlphaCorp", job_role="SDE", total_annual_ctc=4.5, offer_status="accepted")
    assert c1 is True and c1_dup is False

    # Two distinct offers for s3: 7.0 LPA first, then 4.5 LPA -> highest_active must be 7.0, not 4.5!
    upsert_student_offer(db_session, s3, company_name="BetaTech", job_role="Backend", total_annual_ctc=7.0, offer_status="accepted")
    upsert_student_offer(db_session, s3, company_name="GammaSoft", job_role="QA", total_annual_ctc=4.5, offer_status="received")

    # Revoked offer for s4
    o4, _ = upsert_student_offer(db_session, s4, company_name="DeltaInc", job_role="Analyst", total_annual_ctc=5.0, offer_status="received")
    update_offer_status(db_session, o4, "revoked")
    assert s4.placement_status == "offer_revoked"

    # General academic query does NOT automatically exclude placed students
    gen = query_and_evaluate_students(db_session, mandatory_conditions=[{"field": "cgpa", "op": ">=", "value": 8.0}])
    assert len(gen["rows"]) == 4

    # Explicit unplaced_only excludes active-offer students (s2, s3)
    unp = query_and_evaluate_students(db_session, unplaced_only=True)
    assert {r["register_number"] for r in unp["rows"]} == {"21CS501", "21CS504"}

    # Policy: allow upgrades (strictly higher), max_offers=2
    pol = PlacementPolicy(
        name="Upgrade Policy",
        allow_placed_students=True,
        allow_package_upgrade=True,
        require_strictly_higher_package=True,
        max_offers_per_student=2,
        counted_offer_statuses=["received", "accepted"],
        count_withdrawn_declined_revoked=False,
        is_active=True,
    )
    db_session.add(pol)
    db_session.commit()

    # Incoming 6.0 LPA: s1 (unplaced), s2 (4.5 -> 6.0 upgrade), s4 (revoked doesn't count) eligible; s3 has 2 offers & 7.0 > 6.0 -> excluded
    up6 = query_and_evaluate_students(
        db_session,
        evaluate_placement=True,
        incoming_min_lpa=6.0,
        requested_columns=["register_number", "name", "existing_companies", "highest_active_lpa", "package_improvement_lpa", "eligibility_status"],
    )
    assert {r["register_number"] for r in up6["rows"]} == {"21CS501", "21CS502", "21CS504"}

    # Equal 4.5 LPA does NOT qualify s2 under strict upgrade
    up45 = query_and_evaluate_students(db_session, evaluate_placement=True, incoming_min_lpa=4.5)
    assert "21CS502" not in {r["register_number"] for r in up45["rows"]}

    # Lower 3.5 LPA does NOT qualify s2
    up35 = query_and_evaluate_students(db_session, evaluate_placement=True, incoming_min_lpa=3.5)
    assert "21CS502" not in {r["register_number"] for r in up35["rows"]}


def test_compensation_normalization_internship_and_ranges(placement_db):
    db_session = placement_db
    assert normalize_offer_ctc_lpa(50000, "monthly", "INR") == 6.0
    assert normalize_offer_ctc_lpa(600000, "annual_raw", "INR") == 6.0
    assert normalize_offer_ctc_lpa(80000, "annual_raw", "USD") is None  # no unconfigured FX conversion

    comp_range = extract_compensation_from_text("CTC: 4 - 7 LPA")
    assert comp_range["compensation_min_lpa"] == 4.0
    assert comp_range["compensation_max_lpa"] == 7.0
    assert comp_range["ambiguities"]

    confirm_student_import(
        db_session,
        "range.csv",
        _csv(["Reg No", "Name", "CGPA"], [["21CS601", "Placed 5.5", "8.5"]]),
    )
    s = db_session.query(Student).filter(Student.register_number == "21CS601").first()
    upsert_student_offer(db_session, s, company_name="BaseCo", total_annual_ctc=5.5, offer_status="accepted")

    # Range 4-7 LPA overlaps 5.5 LPA -> requires verification (never assumes max=7.0!)
    res_overlap = query_and_evaluate_students(
        db_session,
        evaluate_placement=True,
        incoming_min_lpa=4.0,
        incoming_max_lpa=7.0,
    )
    assert len(res_overlap["rows"]) == 0
    assert len(res_overlap["review_required_rows"]) == 1

    # Internship stipend is NOT compared against full-time annual CTC
    res_intern = query_and_evaluate_students(
        db_session,
        evaluate_placement=True,
        incoming_min_lpa=3.0,
        incoming_opportunity_type="internship",
    )
    assert len(res_intern["rows"]) == 0
    assert len(res_intern["review_required_rows"]) == 1


def test_unstructured_whatsapp_email_conflicts_and_multisheet_export(client, monkeypatch):
    c, db_session = client

    confirm_student_import(
        db_session,
        "cls.csv",
        _csv(
            ["Reg No", "Name", "CGPA", "Standing Arrears", "Skills"],
            [
                ["21CS701", "Unplaced Python", "8.5", "0", "Python, FastAPI"],
                ["21CS702", "Placed Upgrade", "8.8", "0", "Python, React"],
            ],
        ),
    )
    s2 = db_session.query(Student).filter(Student.register_number == "21CS702").first()
    upsert_student_offer(db_session, s2, company_name="OldCo", total_annual_ctc=4.0, offer_status="accepted")

    # 1. Unstructured WhatsApp message with admin deadline + unplaced-only restriction
    whatsapp_msg = (
        "Hiring Alert!\n"
        "Company: NovaPay\n"
        "Role: Backend Engineer\n"
        "CTC: 8 LPA\n"
        "Eligibility: Min CGPA 7.5, no standing arrears, Python required.\n"
        "Only unplaced students are eligible.\n"
        "Last date to apply: 15th Dec via Google Form."
    )
    req_unplaced = parse_company_requirement(db_session, whatsapp_msg, communication_type="whatsapp")
    assert req_unplaced.placed_students_allowed is False
    assert len(req_unplaced.administrative_notes) == 1
    fit_unplaced = evaluate_company_requirement_fit(db_session, req_unplaced)
    # Even though 8 LPA > 4 LPA, company restriction (unplaced only) excludes 21CS702!
    assert {r["register_number"] for r in fit_unplaced["rows"]} == {"21CS701"}

    # 2. Multi-document conflict detection
    req_conflict = parse_company_requirement(
        db_session,
        "Company: CloudNine\nRole: SDE\nMin CGPA: 7.5\nPackage: 8 LPA\nPlaced students allowed for package upgrade.",
        extra_documents=[("email_update.txt", "Min CGPA: 8.0\nPython required.")],
    )
    assert req_conflict.conflicts  # 7.5 vs 8.0 flagged!

    # 3. Screenshot OCR without AI key fails truthfully
    monkeypatch.setattr("backend.config.settings.OPENROUTER_API_KEY", "")
    monkeypatch.setattr("backend.config.settings.GOOGLE_API_KEY", "")
    txt, err = extract_text_from_image_bytes("msg.png", b"\x89PNG\r\n\x1a\n")
    assert txt == ""
    assert "paste the text version" in (err or "").lower()

    # 4. Multi-sheet Excel export creates separate sheets for unplaced vs upgrade candidates
    fit_upgrade = query_and_evaluate_students(
        db_session,
        evaluate_placement=True,
        incoming_min_lpa=8.0,
        requested_columns=["register_number", "name", "eligibility_status", "existing_companies", "highest_active_lpa"],
    )
    assert {r["register_number"] for r in fit_upgrade["rows"]} == {"21CS701", "21CS702"}
    xlsx_bytes, _, _, _ = export_placement_dataset(
        db_session,
        session_id="multi-sheet",
        title="Multi Sheet",
        rows=fit_upgrade["rows"],
        columns=fit_upgrade["columns"],
        export_format="xlsx",
        expected_dataset_hash=fit_upgrade["dataset_version_hash"],
        separate_sheets=True,
    )
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    assert "Consolidated" in wb.sheetnames
    assert len(wb.sheetnames) == 3  # Consolidated + Eligible unplaced student + Eligible package-upgrade candidate
