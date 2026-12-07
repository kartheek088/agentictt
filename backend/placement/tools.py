"""Allowlisted, schema-validated tools for the Placement Intelligence Agent."""

from __future__ import annotations

import contextvars
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from sqlalchemy.orm import Session

from backend.placement.database import PlacementSessionLocal as SessionLocal
from backend.placement.models import (
    CompanyRequirement,
    PlacementContext,
    PlacementOffer,
    PlacementPolicy,
    Student,
    StudentConflict,
    StudentDocument,
)
from backend.placement.deduplication import compute_dataset_version_hash, normalize_register_number
from backend.placement.engine import (
    DEFAULT_COLUMNS,
    SUPPORTED_STUDENT_FIELDS,
    evaluate_company_requirement_fit,
    evaluate_skill_evidence,
    query_and_evaluate_students,
)
from backend.placement.intelligence import fetch_github_profile_evidence, parse_company_requirement
from backend.placement.offers import derive_student_placement_status, normalize_offer_ctc_lpa
from backend.placement.validator import validate_placement_result

_SESSION_ID_CTX: contextvars.ContextVar[str] = contextvars.ContextVar("placement_session_id", default="default")
_OWNER_SCOPE_CTX: contextvars.ContextVar[str] = contextvars.ContextVar("placement_owner_scope", default="local_dev")
_ALLOW_SYNTHETIC_CTX: contextvars.ContextVar[bool] = contextvars.ContextVar("placement_allow_synthetic", default=False)


def _resolve_tool_scope(config: Optional[RunnableConfig] = None) -> tuple[str, str, bool]:
    """Read session_id, owner_scope, and allow_synthetic from RunnableConfig (thread-safe across LangGraph ToolNode)."""
    cfg = (config or {}).get("configurable", {}) if isinstance(config, dict) else {}
    sid = cfg.get("placement_session_id") or _SESSION_ID_CTX.get()
    scope = cfg.get("placement_owner_scope") or _OWNER_SCOPE_CTX.get()
    allow_syn = cfg.get("placement_allow_synthetic")
    if allow_syn is None:
        allow_syn = _ALLOW_SYNTHETIC_CTX.get()
    return str(sid), str(scope), bool(allow_syn)


def get_or_create_placement_context(
    db: Session,
    session_id: str,
    owner_scope: Optional[str] = None,
) -> PlacementContext:
    scope = owner_scope or _OWNER_SCOPE_CTX.get()
    effective_sid = f"{scope}:default" if (session_id == "default" and scope != "local_dev") else session_id
    ctx = db.query(PlacementContext).filter(PlacementContext.session_id == effective_sid).first()
    if ctx:
        if ctx.user_scope and scope and ctx.user_scope != scope:
            raise PermissionError("Access denied: session belongs to a different authenticated user.")
        return ctx
    ctx = PlacementContext(
        session_id=effective_sid,
        user_scope=scope,
        active_section_ids=[],
        mandatory_conditions=[],
        preferred_conditions=[],
        requested_columns=list(DEFAULT_COLUMNS),
        classification_spec={},
        sort_spec={},
        last_result_student_ids=[],
        last_result_snapshot=[],
        dataset_version_hash=compute_dataset_version_hash(db),
        execution_history=[],
    )
    db.add(ctx)
    db.commit()
    db.refresh(ctx)
    return ctx


def _save_context_result(
    db: Session,
    ctx: PlacementContext,
    res: Dict[str, Any],
    mandatory_conditions: Optional[List[Dict[str, Any]]] = None,
    preferred_conditions: Optional[List[Dict[str, Any]]] = None,
    requested_columns: Optional[List[str]] = None,
    classification_mode: str = "",
) -> None:
    if mandatory_conditions is not None:
        ctx.mandatory_conditions = mandatory_conditions
    if preferred_conditions is not None:
        ctx.preferred_conditions = preferred_conditions
    if requested_columns is not None:
        ctx.requested_columns = requested_columns
    if classification_mode:
        ctx.classification_spec = {"mode": classification_mode}
    ctx.last_result_student_ids = res.get("confirmed_student_ids", [])
    ctx.last_result_snapshot = res.get("rows", [])
    ctx.dataset_version_hash = res.get("dataset_version_hash", compute_dataset_version_hash(db))
    ctx.updated_at = datetime.now(timezone.utc)
    db.commit()


@tool
def inspect_placement_context(config: RunnableConfig) -> Dict[str, Any]:
    """Inspect the current user's isolated placement context: active department, sections, company JD, filters, columns, and last result count."""
    db = SessionLocal()
    try:
        sid, scope, _ = _resolve_tool_scope(config)
        ctx = get_or_create_placement_context(db, sid, owner_scope=scope)
        return {
            "session_id": ctx.session_id,
            "active_department_id": ctx.active_department_id,
            "active_section_ids": ctx.active_section_ids,
            "active_company_requirement_id": ctx.active_company_requirement_id,
            "mandatory_conditions": ctx.mandatory_conditions,
            "preferred_conditions": ctx.preferred_conditions,
            "requested_columns": ctx.requested_columns,
            "last_result_count": len(ctx.last_result_snapshot or []),
            "dataset_version_hash": ctx.dataset_version_hash,
        }
    finally:
        db.close()


@tool
def inspect_available_student_data(config: RunnableConfig) -> Dict[str, Any]:
    """Inspect available institutional student data counts, departments, sections, policies, and supported query fields."""
    db = SessionLocal()
    try:
        _, _, allow_syn = _resolve_tool_scope(config)
        q = db.query(Student)
        if not allow_syn:
            q = q.filter(Student.is_synthetic == False)
        total = q.count()
        depts = sorted({s.department_code for s in q.all() if s.department_code})
        secs = sorted({s.section_name for s in q.all() if s.section_name})
        policies = [
            {
                "id": p.id,
                "name": p.name,
                "cgpa_to_percentage_multiplier": p.cgpa_to_percentage_multiplier,
                "cgpa_to_percentage_offset": p.cgpa_to_percentage_offset,
            }
            for p in db.query(PlacementPolicy).filter(PlacementPolicy.is_active == True).all()
        ]
        open_conflicts = db.query(StudentConflict).filter(StudentConflict.status == "open").count()
        return {
            "total_students": total,
            "departments": depts,
            "sections": secs,
            "active_policies": policies,
            "open_conflicts": open_conflicts,
            "supported_fields": sorted(SUPPORTED_STUDENT_FIELDS),
        }
    finally:
        db.close()


@tool
def query_students_structured(
    mandatory_conditions: Optional[List[Dict[str, Any]]] = None,
    preferred_conditions: Optional[List[Dict[str, Any]]] = None,
    required_skills: Optional[List[str]] = None,
    preferred_skills: Optional[List[str]] = None,
    requested_columns: Optional[List[str]] = None,
    classification_mode: str = "",
    sort_by: Optional[str] = None,
    sort_desc: bool = True,
    evaluate_placement: bool = False,
    unplaced_only: bool = False,
    upgrade_only: bool = False,
    incoming_min_lpa: Optional[float] = None,
    incoming_max_lpa: Optional[float] = None,
    config: RunnableConfig = None,
) -> Dict[str, Any]:
    """Query, filter, classify, deduplicate, and project canonical student records using dynamic conditions.
    Set evaluate_placement=True / unplaced_only=True / upgrade_only=True / incoming_min_lpa when placement status or package upgrade rules apply.
    """
    db = SessionLocal()
    try:
        sid, scope, allow_syn = _resolve_tool_scope(config)
        ctx = get_or_create_placement_context(db, sid, owner_scope=scope)
        res = query_and_evaluate_students(
            db,
            department_id=ctx.active_department_id,
            section_ids=ctx.active_section_ids or None,
            mandatory_conditions=mandatory_conditions,
            preferred_conditions=preferred_conditions,
            required_skills=required_skills,
            preferred_skills=preferred_skills,
            requested_columns=requested_columns or ctx.requested_columns or list(DEFAULT_COLUMNS),
            classification_mode=classification_mode,
            sort_by=sort_by,
            sort_desc=sort_desc,
            include_confidential=False,
            allow_synthetic=allow_syn,
            evaluate_placement=evaluate_placement,
            unplaced_only=unplaced_only,
            upgrade_only=upgrade_only,
            incoming_min_lpa=incoming_min_lpa,
            incoming_max_lpa=incoming_max_lpa,
        )
        _save_context_result(
            db,
            ctx,
            res,
            mandatory_conditions=mandatory_conditions or [],
            preferred_conditions=preferred_conditions or [],
            requested_columns=res["columns"],
            classification_mode=classification_mode,
        )
        return res
    finally:
        db.close()


@tool
def retrieve_student_profile(register_number: str, config: RunnableConfig = None) -> Dict[str, Any]:
    """Retrieve a single student's canonical profile, documents, and open conflicts by register number (confidential contact redacted)."""
    db = SessionLocal()
    try:
        _, _, allow_syn = _resolve_tool_scope(config)
        reg = normalize_register_number(register_number)
        s = db.query(Student).filter(Student.register_number == reg).first()
        if not s or (s.is_synthetic and not allow_syn):
            return {"found": False, "error": f"Student '{reg}' not found."}
        docs = (
            db.query(StudentDocument)
            .filter(StudentDocument.student_id == s.id)
            .order_by(StudentDocument.version.desc())
            .all()
        )
        conflicts = (
            db.query(StudentConflict)
            .filter(StudentConflict.student_id == s.id, StudentConflict.status == "open")
            .all()
        )
        return {
            "found": True,
            "register_number": s.register_number,
            "name": s.name,
            "graduation_batch": s.graduation_batch,
            "cgpa": s.cgpa,
            "academic_percentage": s.academic_percentage,
            "tenth_percentage": s.tenth_percentage,
            "twelfth_percentage": s.twelfth_percentage,
            "standing_arrears": s.standing_arrears,
            "history_of_arrears": s.history_of_arrears,
            "placement_status": s.placement_status,
            "technical_skills": s.technical_skills,
            "programming_languages": s.programming_languages,
            "frameworks": s.frameworks,
            "tools_technologies": s.tools_technologies,
            "projects": s.projects,
            "internships": s.internships,
            "certifications": s.certifications,
            "github_username": s.github_username,
            "linkedin_url": s.linkedin_url,
            "documents": [
                {"id": d.id, "type": d.doc_type, "filename": d.filename, "version": d.version, "parse_status": d.parse_status}
                for d in docs
            ],
            "open_conflicts": [
                {"field": c.field_name, "existing": c.existing_value, "incoming": c.incoming_value, "type": c.conflict_type}
                for c in conflicts
            ],
        }
    finally:
        db.close()


@tool
def evaluate_company_fit(company_requirement_id: Optional[int] = None, config: RunnableConfig = None) -> Dict[str, Any]:
    """Evaluate students in the current scope against a stored CompanyRequirement (uses active JD in context if id omitted)."""
    db = SessionLocal()
    try:
        sid, scope, allow_syn = _resolve_tool_scope(config)
        ctx = get_or_create_placement_context(db, sid, owner_scope=scope)
        req_id = company_requirement_id or ctx.active_company_requirement_id
        if not req_id:
            latest = db.query(CompanyRequirement).order_by(CompanyRequirement.id.desc()).first()
            req_id = latest.id if latest else None
        if not req_id:
            return {"success": False, "error": "No company requirement found. Please upload or paste a JD first."}
        req = db.query(CompanyRequirement).filter(CompanyRequirement.id == req_id).first()
        if not req:
            return {"success": False, "error": f"Company requirement {req_id} not found."}

        res = evaluate_company_requirement_fit(
            db,
            req,
            department_id=ctx.active_department_id,
            section_ids=ctx.active_section_ids or None,
            include_confidential=False,
            allow_synthetic=allow_syn,
        )
        ctx.active_company_requirement_id = req.id
        _save_context_result(
            db,
            ctx,
            res,
            mandatory_conditions=res["company_requirement"]["mandatory_conditions"],
            requested_columns=res["columns"],
        )
        return res
    finally:
        db.close()


@tool
def search_skill_and_project_evidence(required_terms: List[str], config: RunnableConfig = None) -> Dict[str, Any]:
    """Search and classify supporting technical/project/internship evidence for students in scope."""
    db = SessionLocal()
    try:
        sid, scope, allow_syn = _resolve_tool_scope(config)
        ctx = get_or_create_placement_context(db, sid, owner_scope=scope)
        q = db.query(Student)
        if not allow_syn:
            q = q.filter(Student.is_synthetic == False)
        if ctx.active_department_id is not None:
            q = q.filter(Student.department_id == ctx.active_department_id)
        if ctx.active_section_ids:
            q = q.filter(Student.section_id.in_(ctx.active_section_ids))

        results = []
        for s in q.order_by(Student.register_number).all():
            ev = evaluate_skill_evidence(db, s, required_terms)
            if ev["matched"] or ev["status"] == "insufficient_information":
                results.append({
                    "register_number": s.register_number,
                    "name": s.name,
                    "evidence_status": ev["status"],
                    "matched_terms": ev["matched"],
                    "missing_terms": ev["missing"],
                    "evidence": ev["evidence"][:4],
                })
        return {"required_terms": required_terms, "count": len(results), "students": results}
    finally:
        db.close()


@tool
def inspect_github_for_student(register_number: str, config: RunnableConfig = None) -> Dict[str, Any]:
    """Fetch public GitHub repository metadata for a student (only use when project/GitHub inspection is needed)."""
    db = SessionLocal()
    try:
        _, _, allow_syn = _resolve_tool_scope(config)
        reg = normalize_register_number(register_number)
        s = db.query(Student).filter(Student.register_number == reg).first()
        if not s or (s.is_synthetic and not allow_syn):
            return {"success": False, "error": f"Student '{reg}' not found."}
        return fetch_github_profile_evidence(db, s, actor="placement_agent")
    finally:
        db.close()


@tool
def detect_student_conflicts() -> Dict[str, Any]:
    """List open academic or identity conflicts requiring faculty review."""
    db = SessionLocal()
    try:
        conflicts = (
            db.query(StudentConflict)
            .filter(StudentConflict.status == "open")
            .order_by(StudentConflict.id.desc())
            .limit(50)
            .all()
        )
        return {
            "open_count": len(conflicts),
            "conflicts": [
                {
                    "id": c.id,
                    "register_number": c.register_number,
                    "type": c.conflict_type,
                    "field": c.field_name,
                    "existing_value": c.existing_value,
                    "incoming_value": c.incoming_value,
                    "existing_source": c.existing_source,
                    "incoming_source": c.incoming_source,
                }
                for c in conflicts
            ],
        }
    finally:
        db.close()


@tool
def validate_current_placement_dataset(config: RunnableConfig = None) -> Dict[str, Any]:
    """Independently validate the current result set in placement context (uniqueness, freshness, mandatory constraints)."""
    db = SessionLocal()
    try:
        sid, scope, allow_syn = _resolve_tool_scope(config)
        ctx = get_or_create_placement_context(db, sid, owner_scope=scope)
        return validate_placement_result(
            db,
            rows=list(ctx.last_result_snapshot or []),
            columns=list(ctx.requested_columns or DEFAULT_COLUMNS),
            mandatory_conditions=list(ctx.mandatory_conditions or []),
            expected_dataset_hash=ctx.dataset_version_hash,
            include_confidential=False,
            allow_synthetic=allow_syn,
            department_id=ctx.active_department_id,
        )
    finally:
        db.close()


@tool
def reset_placement_context(config: RunnableConfig = None) -> Dict[str, Any]:
    """Reset request-specific filters, columns, and cached result in the current placement session."""
    db = SessionLocal()
    try:
        sid, scope, _ = _resolve_tool_scope(config)
        ctx = get_or_create_placement_context(db, sid, owner_scope=scope)
        ctx.mandatory_conditions = []
        ctx.preferred_conditions = []
        ctx.requested_columns = list(DEFAULT_COLUMNS)
        ctx.classification_spec = {}
        ctx.sort_spec = {}
        ctx.group_by = ""
        ctx.last_result_student_ids = []
        ctx.last_result_snapshot = []
        ctx.active_company_requirement_id = None
        ctx.dataset_version_hash = compute_dataset_version_hash(db)
        ctx.updated_at = datetime.now(timezone.utc)
        db.commit()
        return {"reset": True, "session_id": sid}
    finally:
        db.close()


@tool
def retrieve_student_offers(register_number: str, config: RunnableConfig = None) -> Dict[str, Any]:
    """Retrieve a student's placement offer history, active offer count, and highest comparable LPA."""
    db = SessionLocal()
    try:
        _, _, allow_syn = _resolve_tool_scope(config)
        reg = normalize_register_number(register_number)
        s = db.query(Student).filter(Student.register_number == reg).first()
        if not s or (s.is_synthetic and not allow_syn):
            return {"found": False, "error": f"Student '{reg}' not found."}
        offers = db.query(PlacementOffer).filter(PlacementOffer.student_id == s.id).order_by(PlacementOffer.id).all()
        summary = derive_student_placement_status(db, s)
        return {
            "found": True,
            "register_number": s.register_number,
            "name": s.name,
            **summary,
            "offers": [
                {
                    "id": o.id,
                    "offer_uid": o.offer_uid,
                    "company_name": o.company_name,
                    "job_role": o.job_role,
                    "offer_type": o.offer_type,
                    "total_annual_ctc": o.total_annual_ctc,
                    "normalized_lpa": normalize_offer_ctc_lpa(o.total_annual_ctc, o.compensation_period, o.currency),
                    "currency": o.currency,
                    "offer_status": o.offer_status,
                    "offer_date": o.offer_date,
                    "source_ref": o.source_ref,
                }
                for o in offers
            ],
        }
    finally:
        db.close()


@tool
def inspect_placement_policy() -> Dict[str, Any]:
    """Inspect active institutional placement policies (offer limits, upgrade rules, CGPA conversions)."""
    db = SessionLocal()
    try:
        policies = db.query(PlacementPolicy).filter(PlacementPolicy.is_active == True).all()
        return {
            "count": len(policies),
            "policies": [
                {
                    "id": p.id,
                    "name": p.name,
                    "allow_placed_students": p.allow_placed_students,
                    "allow_package_upgrade": p.allow_package_upgrade,
                    "require_strictly_higher_package": p.require_strictly_higher_package,
                    "min_absolute_upgrade_lpa": p.min_absolute_upgrade_lpa,
                    "min_percentage_upgrade": p.min_percentage_upgrade,
                    "max_offers_per_student": p.max_offers_per_student,
                    "counted_offer_statuses": p.counted_offer_statuses,
                    "separate_internship_and_fulltime": p.separate_internship_and_fulltime,
                    "comparison_reference": p.comparison_reference,
                }
                for p in policies
            ],
        }
    finally:
        db.close()


@tool
def interpret_company_communication(raw_text: str, communication_type: str = "announcement", config: RunnableConfig = None) -> Dict[str, Any]:
    """Parse an unstructured company email, WhatsApp message, or announcement and set it as active requirement in context."""
    db = SessionLocal()
    try:
        sid, scope, _ = _resolve_tool_scope(config)
        ctx = get_or_create_placement_context(db, sid, owner_scope=scope)
        req = parse_company_requirement(db, raw_text, communication_type=communication_type, actor="placement_agent")
        ctx.active_company_requirement_id = req.id
        db.commit()
        return {
            "id": req.id,
            "company_name": req.company_name,
            "role": req.role,
            "opportunity_type": req.opportunity_type,
            "compensation_raw": req.compensation_raw,
            "compensation_min_lpa": req.compensation_min_lpa,
            "compensation_max_lpa": req.compensation_max_lpa,
            "placed_students_allowed": req.placed_students_allowed,
            "upgrade_allowed": req.upgrade_allowed,
            "min_cgpa": req.min_cgpa,
            "min_percentage": req.min_percentage,
            "max_standing_arrears": req.max_standing_arrears,
            "mandatory_skills": req.mandatory_skills,
            "preferred_skills": req.preferred_skills,
            "administrative_notes": req.administrative_notes,
            "ambiguities": req.ambiguities,
        }
    finally:
        db.close()


PLACEMENT_AGENT_TOOLS = [
    inspect_placement_context,
    inspect_available_student_data,
    inspect_placement_policy,
    interpret_company_communication,
    query_students_structured,
    retrieve_student_profile,
    retrieve_student_offers,
    evaluate_company_fit,
    search_skill_and_project_evidence,
    inspect_github_for_student,
    detect_student_conflicts,
    validate_current_placement_dataset,
    reset_placement_context,
]
