"""REST API routes for the Placement Intelligence module."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.placement.database import get_placement_db as get_db
from backend.placement.models import (
    CompanyRequirement,
    PlacementOffer,
    PlacementPolicy,
    PlacementReport,
    Student,
    StudentConflict,
    StudentDocument,
)
from backend.placement.agent import run_placement_chat_turn
from backend.placement.deduplication import (
    compute_dataset_version_hash,
    deduplicate_skills,
    normalize_register_number,
)
from backend.placement.engine import (
    DEFAULT_COLUMNS,
    SUPPORTED_STUDENT_FIELDS,
    evaluate_company_requirement_fit,
    query_and_evaluate_students,
)
from backend.placement.export_service import export_placement_dataset
from backend.placement.ingestion import confirm_student_import, preview_student_import
from backend.placement.intelligence import (
    attach_linkedin_evidence,
    extract_text_from_bytes,
    extract_text_from_image_bytes,
    fetch_github_profile_evidence,
    ingest_student_document,
    parse_company_requirement,
)
from backend.placement.offers import (
    derive_student_placement_status,
    normalize_offer_ctc_lpa,
    update_offer_status,
    upsert_student_offer,
)
from backend.placement.security import record_audit, validate_upload
from backend.placement.tools import get_or_create_placement_context
from backend.placement.validator import validate_placement_result

router = APIRouter(prefix="/api/placement", tags=["placement"])


class StudentCreateRequest(BaseModel):
    register_number: str
    name: str
    department_id: Optional[int] = None
    section_id: Optional[int] = None
    academic_year: str = ""
    graduation_batch: str = ""
    semester: Optional[int] = None
    cgpa: Optional[float] = None
    academic_percentage: Optional[float] = None
    tenth_percentage: Optional[float] = None
    twelfth_percentage: Optional[float] = None
    standing_arrears: Optional[int] = None
    history_of_arrears: Optional[int] = None
    placement_status: str = "unplaced"
    placed_company: str = ""
    email: str = ""
    phone: str = ""
    linkedin_url: str = ""
    github_username: str = ""
    technical_skills: List[str] = Field(default_factory=list)


class StudentUpdateRequest(BaseModel):
    name: Optional[str] = None
    department_id: Optional[int] = None
    section_id: Optional[int] = None
    graduation_batch: Optional[str] = None
    cgpa: Optional[float] = None
    academic_percentage: Optional[float] = None
    tenth_percentage: Optional[float] = None
    twelfth_percentage: Optional[float] = None
    standing_arrears: Optional[int] = None
    history_of_arrears: Optional[int] = None
    placement_status: Optional[str] = None
    placed_company: Optional[str] = None
    linkedin_url: Optional[str] = None
    github_username: Optional[str] = None
    technical_skills: Optional[List[str]] = None


class ConflictResolveRequest(BaseModel):
    action: str  # keep_existing | accept_incoming | dismiss
    note: str = ""


class PolicyCreateRequest(BaseModel):
    name: str
    department_id: Optional[int] = None
    cgpa_to_percentage_multiplier: Optional[float] = None
    cgpa_to_percentage_offset: Optional[float] = None
    eligible_batches: List[str] = Field(default_factory=list)
    allow_placed_students: Optional[bool] = None
    allow_package_upgrade: Optional[bool] = None
    require_strictly_higher_package: Optional[bool] = None
    min_absolute_upgrade_lpa: Optional[float] = None
    min_percentage_upgrade: Optional[float] = None
    max_offers_per_student: Optional[int] = None
    counted_offer_statuses: List[str] = Field(default_factory=lambda: ["received", "accepted"])
    count_withdrawn_declined_revoked: bool = False
    separate_internship_and_fulltime: bool = True
    comparison_reference: str = "highest_active"
    require_faculty_approval_for_exceptions: bool = True
    rules: Dict[str, Any] = Field(default_factory=dict)
    source_ref: str = "institutional_config"


class OfferCreateRequest(BaseModel):
    company_name: str
    job_role: str = ""
    drive_id: str = ""
    offer_date: str = ""
    offer_type: str = "full_time"
    total_annual_ctc: Optional[float] = None
    fixed_compensation: Optional[float] = None
    variable_compensation: Optional[float] = None
    internship_stipend: Optional[float] = None
    currency: str = "INR"
    compensation_period: str = "annual_lpa"
    offer_status: str = "received"
    source_ref: str = "manual"
    offer_uid: Optional[str] = None


class OfferStatusUpdateRequest(BaseModel):
    offer_status: str


class CompanyRequirementUpdateRequest(BaseModel):
    company_name: Optional[str] = None
    role: Optional[str] = None
    eligible_departments: Optional[List[str]] = None
    graduation_batch: Optional[str] = None
    min_cgpa: Optional[float] = None
    min_percentage: Optional[float] = None
    max_standing_arrears: Optional[int] = None
    allow_history_of_arrears: Optional[bool] = None
    mandatory_skills: Optional[List[str]] = None
    preferred_skills: Optional[List[str]] = None
    internship_requirements: Optional[str] = None


class PlacementQueryRequest(BaseModel):
    session_id: str = "default"
    department_id: Optional[int] = None
    section_ids: Optional[List[int]] = None
    mandatory_conditions: List[Dict[str, Any]] = Field(default_factory=list)
    preferred_conditions: List[Dict[str, Any]] = Field(default_factory=list)
    required_skills: List[str] = Field(default_factory=list)
    preferred_skills: List[str] = Field(default_factory=list)
    requested_columns: List[str] = Field(default_factory=lambda: list(DEFAULT_COLUMNS))
    classification_mode: str = ""
    sort_by: Optional[str] = None
    sort_desc: bool = True
    include_confidential: bool = False


class PlacementChatRequest(BaseModel):
    session_id: str = "default"
    message: str
    active_department_id: Optional[int] = None
    active_section_ids: Optional[List[int]] = None


class PlacementExportRequest(BaseModel):
    session_id: str = "default"
    export_format: str = "xlsx"
    title: str = ""
    include_confidential: bool = False
    separate_sheets: bool = False


class LinkedInAttachRequest(BaseModel):
    linkedin_url: str = ""
    profile_text: str = ""


class GitHubInspectRequest(BaseModel):
    github_username: Optional[str] = None


def _serialize_student(s: Student, include_confidential: bool = False) -> Dict[str, Any]:
    out = {
        "id": s.id,
        "register_number": s.register_number,
        "name": s.name,
        "department_id": s.department_id,
        "department": s.department_code or "",
        "section_id": s.section_id,
        "section": s.section_name or "",
        "academic_year": s.academic_year,
        "graduation_batch": s.graduation_batch,
        "semester": s.semester,
        "cgpa": s.cgpa,
        "academic_percentage": s.academic_percentage,
        "tenth_percentage": s.tenth_percentage,
        "twelfth_percentage": s.twelfth_percentage,
        "standing_arrears": s.standing_arrears,
        "history_of_arrears": s.history_of_arrears,
        "placement_status": s.placement_status,
        "placed_company": s.placed_company,
        "linkedin_url": s.linkedin_url,
        "github_username": s.github_username,
        "portfolio_url": s.portfolio_url,
        "technical_skills": s.technical_skills,
        "programming_languages": s.programming_languages,
        "frameworks": s.frameworks,
        "tools_technologies": s.tools_technologies,
        "projects": s.projects,
        "internships": s.internships,
        "certifications": s.certifications,
        "achievements": s.achievements,
        "verification_status": s.verification_status,
        "conflict_status": s.conflict_status,
        "source_metadata": s.source_metadata,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
    }
    if include_confidential:
        out["email"] = s.email
        out["phone"] = s.phone
    return out


@router.get("/overview")
def placement_overview(db: Session = Depends(get_db)):
    total_students = db.query(Student).filter(Student.is_synthetic == False).count()
    unplaced = db.query(Student).filter(Student.is_synthetic == False, Student.placement_status == "unplaced").count()
    placed = db.query(Student).filter(Student.is_synthetic == False, Student.placement_status == "placed").count()
    open_conflicts = db.query(StudentConflict).filter(StudentConflict.status == "open").count()
    jds = db.query(CompanyRequirement).count()
    reports = db.query(PlacementReport).count()
    policies = db.query(PlacementPolicy).filter(PlacementPolicy.is_active == True).count()
    all_students = db.query(Student.department_code, Student.section_name).filter(Student.is_synthetic == False).all()
    depts = sorted({r[0] for r in all_students if r[0]})
    secs = sorted({r[1] for r in all_students if r[1]})
    return {
        "total_students": total_students,
        "unplaced_students": unplaced,
        "placed_students": placed,
        "open_conflicts": open_conflicts,
        "company_requirements": jds,
        "reports_count": reports,
        "active_policies": policies,
        "departments": depts,
        "sections": secs,
        "supported_fields": sorted(SUPPORTED_STUDENT_FIELDS),
        "dataset_version_hash": compute_dataset_version_hash(db),
    }


@router.get("/students")
def list_students(
    department_id: Optional[int] = None,
    section_id: Optional[int] = None,
    department_code: Optional[str] = None,
    section_name: Optional[str] = None,
    placement_status: Optional[str] = None,
    search: str = "",
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    q = db.query(Student).filter(Student.is_synthetic == False)
    if department_id is not None:
        q = q.filter(Student.department_id == department_id)
    if section_id is not None:
        q = q.filter(Student.section_id == section_id)
    if department_code:
        q = q.filter(Student.department_code == department_code)
    if section_name:
        q = q.filter(Student.section_name == section_name)
    if placement_status:
        q = q.filter(Student.placement_status == placement_status)
    if search.strip():
        like = f"%{search.strip()}%"
        q = q.filter((Student.name.ilike(like)) | (Student.register_number.ilike(like)))
    total = q.count()
    rows = q.order_by(Student.register_number).offset(offset).limit(limit).all()
    return {
        "total": total,
        "students": [_serialize_student(s, include_confidential=False) for s in rows],
    }


@router.post("/students", status_code=201)
def create_student(payload: StudentCreateRequest, db: Session = Depends(get_db)):
    reg = normalize_register_number(payload.register_number)
    if not reg or not payload.name.strip():
        raise HTTPException(status_code=400, detail="register_number and name are required.")
    existing = db.query(Student).filter(Student.register_number == reg).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"Student with register_number '{reg}' already exists.")

    s = Student(
        register_number=reg,
        name=payload.name.strip(),
        department_id=payload.department_id,
        section_id=payload.section_id,
        academic_year=payload.academic_year,
        graduation_batch=payload.graduation_batch,
        semester=payload.semester,
        cgpa=payload.cgpa,
        academic_percentage=payload.academic_percentage,
        tenth_percentage=payload.tenth_percentage,
        twelfth_percentage=payload.twelfth_percentage,
        standing_arrears=payload.standing_arrears,
        history_of_arrears=payload.history_of_arrears,
        placement_status=payload.placement_status,
        placed_company=payload.placed_company,
        email=payload.email,
        phone=payload.phone,
        linkedin_url=payload.linkedin_url,
        github_username=payload.github_username,
        technical_skills=deduplicate_skills(payload.technical_skills),
        source_metadata={"academic_source": "manual_entry"},
        verification_status="imported",
    )
    db.add(s)
    db.flush()
    record_audit(db, "faculty", "student_created", "student", s.id, {"register_number": reg})
    db.commit()
    db.refresh(s)
    return _serialize_student(s)


@router.put("/students/{student_id}")
def update_student(student_id: int, payload: StudentUpdateRequest, db: Session = Depends(get_db)):
    s = db.query(Student).filter(Student.id == student_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Student not found.")
    data = payload.model_dump(exclude_unset=True)
    if "technical_skills" in data and data["technical_skills"] is not None:
        data["technical_skills"] = deduplicate_skills(data["technical_skills"])
    for k, v in data.items():
        setattr(s, k, v)
    s.updated_at = datetime.now(timezone.utc)
    record_audit(db, "faculty", "student_updated", "student", s.id, {"fields": list(data.keys())})
    db.commit()
    db.refresh(s)
    return _serialize_student(s)


@router.post("/import/preview")
async def import_preview(
    file: UploadFile = File(...),
    custom_mapping_json: str = Form(default=""),
    db: Session = Depends(get_db),
):
    content = await file.read()
    custom_mapping = json.loads(custom_mapping_json) if custom_mapping_json.strip() else None
    try:
        return preview_student_import(db, file.filename or "upload.xlsx", content, custom_mapping=custom_mapping)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/import/confirm")
async def import_confirm(
    file: UploadFile = File(...),
    custom_mapping_json: str = Form(default=""),
    source_label: str = Form(default=""),
    db: Session = Depends(get_db),
):
    content = await file.read()
    custom_mapping = json.loads(custom_mapping_json) if custom_mapping_json.strip() else None
    try:
        return confirm_student_import(
            db,
            file.filename or "upload.xlsx",
            content,
            custom_mapping=custom_mapping,
            source_label=source_label or None,
            actor="faculty",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/students/{student_id}/documents")
async def upload_student_document(
    student_id: int,
    file: UploadFile = File(...),
    doc_type: str = Form(default="resume"),
    db: Session = Depends(get_db),
):
    s = db.query(Student).filter(Student.id == student_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Student not found.")
    content = await file.read()
    try:
        return ingest_student_document(db, s, file.filename or "resume.pdf", content, doc_type=doc_type)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/students/{student_id}/documents")
def list_student_documents(student_id: int, db: Session = Depends(get_db)):
    docs = (
        db.query(StudentDocument)
        .filter(StudentDocument.student_id == student_id)
        .order_by(StudentDocument.version.desc())
        .all()
    )
    return [
        {
            "id": d.id,
            "doc_type": d.doc_type,
            "filename": d.filename,
            "version": d.version,
            "is_latest": d.is_latest,
            "content_hash": d.content_hash,
            "parse_status": d.parse_status,
            "parse_error": d.parse_error,
            "evidence_snippets": d.evidence_snippets,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }
        for d in docs
    ]


@router.post("/students/{student_id}/github")
def inspect_student_github(student_id: int, payload: GitHubInspectRequest, db: Session = Depends(get_db)):
    s = db.query(Student).filter(Student.id == student_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Student not found.")
    return fetch_github_profile_evidence(db, s, github_username_or_url=payload.github_username)


@router.post("/students/{student_id}/linkedin")
def attach_student_linkedin(student_id: int, payload: LinkedInAttachRequest, db: Session = Depends(get_db)):
    s = db.query(Student).filter(Student.id == student_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Student not found.")
    return attach_linkedin_evidence(db, s, linkedin_url=payload.linkedin_url, profile_text=payload.profile_text)


@router.get("/students/{student_id}/offers")
def list_student_offers(student_id: int, db: Session = Depends(get_db)):
    s = db.query(Student).filter(Student.id == student_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Student not found.")
    offers = db.query(PlacementOffer).filter(PlacementOffer.student_id == s.id).order_by(PlacementOffer.id).all()
    summary = derive_student_placement_status(db, s)
    return {
        "student_id": s.id,
        "register_number": s.register_number,
        **summary,
        "offers": [
            {
                "id": o.id,
                "offer_uid": o.offer_uid,
                "company_name": o.company_name,
                "job_role": o.job_role,
                "drive_id": o.drive_id,
                "offer_date": o.offer_date,
                "offer_type": o.offer_type,
                "total_annual_ctc": o.total_annual_ctc,
                "normalized_lpa": normalize_offer_ctc_lpa(o.total_annual_ctc, o.compensation_period, o.currency),
                "internship_stipend": o.internship_stipend,
                "currency": o.currency,
                "compensation_period": o.compensation_period,
                "offer_status": o.offer_status,
                "source_ref": o.source_ref,
                "updated_at": o.updated_at.isoformat() if o.updated_at else None,
            }
            for o in offers
        ],
    }


@router.post("/students/{student_id}/offers", status_code=201)
def create_student_offer(student_id: int, payload: OfferCreateRequest, db: Session = Depends(get_db)):
    s = db.query(Student).filter(Student.id == student_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Student not found.")
    offer, created = upsert_student_offer(db, s, **payload.model_dump(), actor="faculty")
    return {"created": created, "offer_id": offer.id, "offer_uid": offer.offer_uid, "placement_status": s.placement_status}


@router.patch("/offers/{offer_id}/status")
def patch_offer_status(offer_id: int, payload: OfferStatusUpdateRequest, db: Session = Depends(get_db)):
    o = db.query(PlacementOffer).filter(PlacementOffer.id == offer_id).first()
    if not o:
        raise HTTPException(status_code=404, detail="Offer not found.")
    try:
        updated = update_offer_status(db, o, payload.offer_status, actor="faculty")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"id": updated.id, "offer_status": updated.offer_status}


@router.get("/conflicts")
def list_conflicts(status: str = "open", db: Session = Depends(get_db)):
    rows = db.query(StudentConflict).filter(StudentConflict.status == status).order_by(StudentConflict.id.desc()).all()
    return [
        {
            "id": c.id,
            "student_id": c.student_id,
            "register_number": c.register_number,
            "conflict_type": c.conflict_type,
            "field_name": c.field_name,
            "existing_value": c.existing_value,
            "incoming_value": c.incoming_value,
            "existing_source": c.existing_source,
            "incoming_source": c.incoming_source,
            "status": c.status,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }
        for c in rows
    ]


@router.post("/conflicts/{conflict_id}/resolve")
def resolve_conflict(conflict_id: int, payload: ConflictResolveRequest, db: Session = Depends(get_db)):
    c = db.query(StudentConflict).filter(StudentConflict.id == conflict_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Conflict not found.")
    if payload.action not in ("keep_existing", "accept_incoming", "dismiss"):
        raise HTTPException(status_code=400, detail="Invalid resolution action.")

    if payload.action == "accept_incoming" and c.student_id and c.conflict_type == "academic_mismatch":
        s = db.query(Student).filter(Student.id == c.student_id).first()
        if s and hasattr(s, c.field_name):
            val: Any = c.incoming_value
            if c.field_name in ("cgpa", "academic_percentage", "tenth_percentage", "twelfth_percentage"):
                val = float(val)
            elif c.field_name in ("standing_arrears", "history_of_arrears"):
                val = int(float(val))
            setattr(s, c.field_name, val)
            s.updated_at = datetime.now(timezone.utc)

    c.status = "dismissed" if payload.action == "dismiss" else "resolved"
    c.resolution_note = payload.note or payload.action
    c.resolved_at = datetime.now(timezone.utc)

    if c.student_id:
        remaining = (
            db.query(StudentConflict)
            .filter(StudentConflict.student_id == c.student_id, StudentConflict.status == "open", StudentConflict.id != c.id)
            .count()
        )
        if remaining == 0:
            s = db.query(Student).filter(Student.id == c.student_id).first()
            if s:
                s.conflict_status = "clean"

    record_audit(db, "faculty", "conflict_resolved", "student_conflict", c.id, {"action": payload.action})
    db.commit()
    return {"resolved": True, "conflict_id": c.id, "status": c.status}


@router.get("/policies")
def list_policies(db: Session = Depends(get_db)):
    return [
        {
            "id": p.id,
            "name": p.name,
            "department_id": p.department_id,
            "cgpa_to_percentage_multiplier": p.cgpa_to_percentage_multiplier,
            "cgpa_to_percentage_offset": p.cgpa_to_percentage_offset,
            "eligible_batches": p.eligible_batches,
            "allow_placed_students": p.allow_placed_students,
            "allow_package_upgrade": p.allow_package_upgrade,
            "require_strictly_higher_package": p.require_strictly_higher_package,
            "min_absolute_upgrade_lpa": p.min_absolute_upgrade_lpa,
            "min_percentage_upgrade": p.min_percentage_upgrade,
            "max_offers_per_student": p.max_offers_per_student,
            "counted_offer_statuses": p.counted_offer_statuses,
            "count_withdrawn_declined_revoked": p.count_withdrawn_declined_revoked,
            "separate_internship_and_fulltime": p.separate_internship_and_fulltime,
            "comparison_reference": p.comparison_reference,
            "require_faculty_approval_for_exceptions": p.require_faculty_approval_for_exceptions,
            "rules": p.rules,
            "source_ref": p.source_ref,
            "is_active": p.is_active,
        }
        for p in db.query(PlacementPolicy).order_by(PlacementPolicy.id.desc()).all()
    ]


@router.post("/policies", status_code=201)
def create_policy(payload: PolicyCreateRequest, db: Session = Depends(get_db)):
    pol = PlacementPolicy(**payload.model_dump(), is_active=True)
    db.add(pol)
    record_audit(db, "faculty", "policy_created", "placement_policy", payload.name, {})
    db.commit()
    db.refresh(pol)
    return {"id": pol.id, "name": pol.name, "is_active": pol.is_active}


@router.put("/policies/{policy_id}")
def update_policy(policy_id: int, payload: PolicyCreateRequest, db: Session = Depends(get_db)):
    pol = db.query(PlacementPolicy).filter(PlacementPolicy.id == policy_id).first()
    if not pol:
        raise HTTPException(status_code=404, detail="Policy not found.")
    for k, v in payload.model_dump().items():
        setattr(pol, k, v)
    record_audit(db, "faculty", "policy_updated", "placement_policy", pol.id, {"name": pol.name})
    db.commit()
    return {"id": pol.id, "name": pol.name, "is_active": pol.is_active}


@router.get("/company-requirements")
def list_company_requirements(db: Session = Depends(get_db)):
    rows = db.query(CompanyRequirement).order_by(CompanyRequirement.id.desc()).all()
    return [
        {
            "id": r.id,
            "company_name": r.company_name,
            "role": r.role,
            "source_filename": r.source_filename,
            "eligible_departments": r.eligible_departments,
            "graduation_batch": r.graduation_batch,
            "min_cgpa": r.min_cgpa,
            "min_percentage": r.min_percentage,
            "max_standing_arrears": r.max_standing_arrears,
            "allow_history_of_arrears": r.allow_history_of_arrears,
            "mandatory_skills": r.mandatory_skills,
            "preferred_skills": r.preferred_skills,
            "internship_requirements": r.internship_requirements,
            "opportunity_type": r.opportunity_type,
            "compensation_raw": r.compensation_raw,
            "compensation_min_lpa": r.compensation_min_lpa,
            "compensation_max_lpa": r.compensation_max_lpa,
            "placed_students_allowed": r.placed_students_allowed,
            "upgrade_allowed": r.upgrade_allowed,
            "administrative_notes": r.administrative_notes,
            "ambiguities": r.ambiguities,
            "conflicts": r.conflicts,
            "extraction_notes": r.extraction_notes,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.post("/company-requirements/analyze")
async def analyze_company_requirement(
    raw_text: str = Form(default=""),
    company_name: str = Form(default=""),
    role: str = Form(default=""),
    communication_type: str = Form(default="jd"),
    file: Optional[UploadFile] = File(default=None),
    files: Optional[List[UploadFile]] = File(default=None),
    db: Session = Depends(get_db),
):
    docs_extracted: List[tuple[str, str]] = []
    all_files: List[UploadFile] = []
    if file is not None:
        all_files.append(file)
    if files:
        all_files.extend(files)

    for uf in all_files:
        content = await uf.read()
        fname = uf.filename or "communication.txt"
        err = validate_upload(fname, content)
        if err:
            raise HTTPException(status_code=400, detail=err)
        ext = "." + fname.rsplit(".", 1)[-1].lower() if "." in fname else ""
        if ext in (".png", ".jpg", ".jpeg", ".webp"):
            extracted_text, parse_err = extract_text_from_image_bytes(fname, content)
            if communication_type == "jd":
                communication_type = "screenshot"
        else:
            extracted_text, parse_err = extract_text_from_bytes(fname, content)
        if parse_err:
            raise HTTPException(status_code=400, detail=parse_err)
        docs_extracted.append((fname, extracted_text))

    primary_text = raw_text.strip()
    primary_fname = ""
    extra_docs: List[tuple[str, str]] = []
    if primary_text:
        extra_docs = docs_extracted
    elif docs_extracted:
        primary_fname, primary_text = docs_extracted[0]
        extra_docs = docs_extracted[1:]

    if not primary_text:
        raise HTTPException(status_code=400, detail="Provide communication text or upload PDF/DOCX/TXT/screenshot files.")

    req = parse_company_requirement(
        db,
        primary_text,
        company_name=company_name,
        role=role,
        source_filename=primary_fname,
        communication_type=communication_type,
        extra_documents=extra_docs,
    )
    return {
        "id": req.id,
        "company_name": req.company_name,
        "role": req.role,
        "communication_type": req.communication_type,
        "eligible_departments": req.eligible_departments,
        "graduation_batch": req.graduation_batch,
        "min_cgpa": req.min_cgpa,
        "min_percentage": req.min_percentage,
        "max_standing_arrears": req.max_standing_arrears,
        "allow_history_of_arrears": req.allow_history_of_arrears,
        "mandatory_skills": req.mandatory_skills,
        "preferred_skills": req.preferred_skills,
        "internship_requirements": req.internship_requirements,
        "opportunity_type": req.opportunity_type,
        "compensation_raw": req.compensation_raw,
        "compensation_min_lpa": req.compensation_min_lpa,
        "compensation_max_lpa": req.compensation_max_lpa,
        "placed_students_allowed": req.placed_students_allowed,
        "upgrade_allowed": req.upgrade_allowed,
        "administrative_notes": req.administrative_notes,
        "ambiguities": req.ambiguities,
        "conflicts": req.conflicts,
        "extraction_notes": req.extraction_notes,
    }


@router.put("/company-requirements/{req_id}")
def update_company_requirement(req_id: int, payload: CompanyRequirementUpdateRequest, db: Session = Depends(get_db)):
    req = db.query(CompanyRequirement).filter(CompanyRequirement.id == req_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Company requirement not found.")
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(req, k, v)
    record_audit(db, "faculty", "company_jd_updated", "company_requirement", req.id, {"fields": list(data.keys())})
    db.commit()
    return {"updated": True, "id": req.id}


def _ctx_for_request(db: Session, session_id: str, request: Request):
    owner_scope = getattr(request.state, "user_scope", "local_dev")
    try:
        return get_or_create_placement_context(db, session_id, owner_scope=owner_scope)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/company-requirements/{req_id}/evaluate")
def evaluate_company_jd(
    req_id: int,
    request: Request,
    session_id: str = "default",
    department_id: Optional[int] = None,
    db: Session = Depends(get_db),
):
    req = db.query(CompanyRequirement).filter(CompanyRequirement.id == req_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Company requirement not found.")
    ctx = _ctx_for_request(db, session_id, request)
    res = evaluate_company_requirement_fit(db, req, department_id=department_id)
    ctx.active_company_requirement_id = req.id
    ctx.mandatory_conditions = res["company_requirement"]["mandatory_conditions"]
    ctx.requested_columns = res["columns"]
    ctx.last_result_student_ids = res["confirmed_student_ids"]
    ctx.last_result_snapshot = res["rows"]
    ctx.dataset_version_hash = res["dataset_version_hash"]
    db.commit()
    return res


@router.post("/query")
def run_structured_query(payload: PlacementQueryRequest, request: Request, db: Session = Depends(get_db)):
    ctx = _ctx_for_request(db, payload.session_id, request)
    res = query_and_evaluate_students(
        db,
        department_id=payload.department_id,
        section_ids=payload.section_ids,
        mandatory_conditions=payload.mandatory_conditions,
        preferred_conditions=payload.preferred_conditions,
        required_skills=payload.required_skills,
        preferred_skills=payload.preferred_skills,
        requested_columns=payload.requested_columns,
        classification_mode=payload.classification_mode,
        sort_by=payload.sort_by,
        sort_desc=payload.sort_desc,
        include_confidential=payload.include_confidential,
    )
    validation = validate_placement_result(
        db,
        rows=res["rows"],
        columns=res["columns"],
        mandatory_conditions=payload.mandatory_conditions,
        expected_dataset_hash=res["dataset_version_hash"],
        include_confidential=payload.include_confidential,
        department_id=payload.department_id,
    )
    ctx.active_department_id = payload.department_id
    ctx.active_section_ids = payload.section_ids or []
    ctx.mandatory_conditions = payload.mandatory_conditions
    ctx.preferred_conditions = payload.preferred_conditions
    ctx.requested_columns = res["columns"]
    ctx.last_result_student_ids = res["confirmed_student_ids"]
    ctx.last_result_snapshot = res["rows"]
    ctx.dataset_version_hash = res["dataset_version_hash"]
    db.commit()
    res["validation"] = validation
    return res


@router.post("/chat")
def placement_chat(payload: PlacementChatRequest, request: Request, db: Session = Depends(get_db)):
    owner_scope = getattr(request.state, "user_scope", "local_dev")
    try:
        return run_placement_chat_turn(
            db,
            session_id=payload.session_id,
            message=payload.message,
            owner_scope=owner_scope,
            active_department_id=payload.active_department_id,
            active_section_ids=payload.active_section_ids,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.get("/context")
def get_placement_context(request: Request, session_id: str = "default", db: Session = Depends(get_db)):
    ctx = _ctx_for_request(db, session_id, request)
    return {
        "session_id": ctx.session_id,
        "active_department_id": ctx.active_department_id,
        "active_section_ids": ctx.active_section_ids,
        "active_company_requirement_id": ctx.active_company_requirement_id,
        "mandatory_conditions": ctx.mandatory_conditions,
        "preferred_conditions": ctx.preferred_conditions,
        "requested_columns": ctx.requested_columns,
        "dataset": {
            "columns": ctx.requested_columns or [],
            "rows": ctx.last_result_snapshot or [],
            "dataset_version_hash": ctx.dataset_version_hash,
        },
        "execution_history": ctx.execution_history or [],
    }


@router.post("/context/reset")
def reset_context(request: Request, session_id: str = "default", db: Session = Depends(get_db)):
    ctx = _ctx_for_request(db, session_id, request)
    ctx.mandatory_conditions = []
    ctx.preferred_conditions = []
    ctx.requested_columns = list(DEFAULT_COLUMNS)
    ctx.active_company_requirement_id = None
    ctx.last_result_student_ids = []
    ctx.last_result_snapshot = []
    ctx.dataset_version_hash = compute_dataset_version_hash(db)
    db.commit()
    return {"reset": True, "session_id": session_id}


@router.post("/export")
def export_dataset(payload: PlacementExportRequest, request: Request, db: Session = Depends(get_db)):
    ctx = _ctx_for_request(db, payload.session_id, request)
    try:
        file_bytes, filename, media_type, _report = export_placement_dataset(
            db,
            session_id=payload.session_id,
            title=payload.title,
            rows=list(ctx.last_result_snapshot or []),
            columns=list(ctx.requested_columns or DEFAULT_COLUMNS),
            export_format=payload.export_format,
            mandatory_conditions=list(ctx.mandatory_conditions or []),
            expected_dataset_hash=ctx.dataset_version_hash,
            include_confidential=payload.include_confidential,
            department_id=ctx.active_department_id,
            separate_sheets=payload.separate_sheets,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return Response(
        content=file_bytes,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/reports")
def list_reports(db: Session = Depends(get_db)):
    rows = db.query(PlacementReport).order_by(PlacementReport.id.desc()).limit(50).all()
    return [
        {
            "id": r.id,
            "session_id": r.session_id,
            "title": r.title,
            "prompt": r.prompt,
            "interpreted_constraints": r.interpreted_constraints,
            "columns": r.columns,
            "row_count": r.row_count,
            "export_format": r.export_format,
            "dataset_version_hash": r.dataset_version_hash,
            "validation_report": r.validation_report,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.post("/reports/{report_id}/rerun")
def rerun_report(report_id: int, db: Session = Depends(get_db)):
    r = db.query(PlacementReport).filter(PlacementReport.id == report_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Report not found.")
    mandatory = (r.interpreted_constraints or {}).get("mandatory", [])
    res = query_and_evaluate_students(
        db,
        mandatory_conditions=mandatory,
        requested_columns=r.columns or list(DEFAULT_COLUMNS),
    )
    return {"report_id": r.id, "title": r.title, "rerun_result": res}
