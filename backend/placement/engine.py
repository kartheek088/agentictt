"""Deterministic constraint evaluation, semantic evidence matching, dynamic classification, and dataset projection."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from backend.placement.models import (
    CompanyRequirement,
    PlacementPolicy,
    Student,
    StudentConflict,
    StudentDocument,
)
from backend.placement.deduplication import (
    compute_dataset_version_hash,
    deduplicate_student_records,
    normalize_skill_name,
)
from backend.placement.intelligence import SEMANTIC_EVIDENCE_RULES
from backend.placement.offers import evaluate_student_placement_eligibility
from backend.placement.security import CONFIDENTIAL_FIELDS, redact_confidential_fields

# Supported canonical query/output fields (never fabricate unsupported fields)
SUPPORTED_STUDENT_FIELDS = {
    "id",
    "register_number",
    "name",
    "department",
    "section",
    "academic_year",
    "graduation_batch",
    "semester",
    "cgpa",
    "academic_percentage",
    "tenth_percentage",
    "twelfth_percentage",
    "standing_arrears",
    "history_of_arrears",
    "placement_status",
    "placed_company",
    "email",
    "phone",
    "linkedin_url",
    "github_username",
    "portfolio_url",
    "technical_skills",
    "programming_languages",
    "frameworks",
    "tools_technologies",
    "projects",
    "internships",
    "certifications",
    "achievements",
    "verification_status",
    "conflict_status",
    "missing_fields",
    "evidence_summary",
    "eligibility_status",
    "classification_group",
    "existing_companies",
    "existing_packages_lpa",
    "highest_active_lpa",
    "incoming_package_lpa",
    "package_improvement_lpa",
    "active_offer_count",
    "remaining_offer_capacity",
    "placement_eligibility_status",
    "placement_eligibility_explanation",
}

DEFAULT_COLUMNS = [
    "register_number",
    "name",
    "department",
    "section",
    "cgpa",
    "academic_percentage",
    "standing_arrears",
    "placement_status",
    "technical_skills",
]


def _dept_section_maps(_db: Session) -> Tuple[Dict[int, str], Dict[int, str]]:
    return {}, {}


def _get_active_policy(db: Session, department_id: Optional[int] = None) -> Optional[PlacementPolicy]:
    q = db.query(PlacementPolicy).filter(PlacementPolicy.is_active == True)
    if department_id is not None:
        dept_pol = q.filter(PlacementPolicy.department_id == department_id).first()
        if dept_pol:
            return dept_pol
    return q.filter(PlacementPolicy.department_id.is_(None)).first() or q.first()


def _student_field_value(
    s: Student,
    field: str,
    dept_map: Dict[int, str],
    sec_map: Dict[int, str],
    policy: Optional[PlacementPolicy] = None,
) -> Tuple[Any, Optional[str]]:
    """Return (value, conversion_note). Never invents CGPA<->percentage without an active PlacementPolicy."""
    if field == "department":
        return s.department_code or dept_map.get(s.department_id or -1, ""), None
    if field == "section":
        return s.section_name or sec_map.get(s.section_id or -1, ""), None
    if field == "academic_percentage":
        if s.academic_percentage is not None:
            return s.academic_percentage, None
        if s.cgpa is not None and policy and policy.cgpa_to_percentage_multiplier is not None:
            offset = policy.cgpa_to_percentage_offset or 0.0
            converted = round(s.cgpa * policy.cgpa_to_percentage_multiplier + offset, 2)
            return converted, f"Converted from CGPA using policy '{policy.name}'"
        return None, None
    if field == "missing_fields":
        missing = []
        for f in ("cgpa", "academic_percentage", "standing_arrears", "history_of_arrears", "graduation_batch"):
            if getattr(s, f) is None or getattr(s, f) == "":
                missing.append(f)
        if not (s.technical_skills or s.programming_languages or s.projects):
            missing.append("technical_evidence")
        return missing, None
    return getattr(s, field, None), None


def _compare(actual: Any, op: str, expected: Any) -> Tuple[bool, bool]:
    """Evaluate (matched, is_unknown). Strict inclusive vs exclusive comparisons."""
    if op == "is_null":
        return (actual is None or actual == "" or actual == []), False
    if op == "not_null":
        return (actual is not None and actual != "" and actual != []), False

    if actual is None or actual == "":
        return False, True

    if op in (">", ">=", "<", "<=", "==", "=", "!="):
        try:
            a_num = float(actual)
            e_num = float(expected)
            if op == ">":
                return a_num > e_num, False
            if op == ">=":
                return a_num >= e_num, False
            if op == "<":
                return a_num < e_num, False
            if op == "<=":
                return a_num <= e_num, False
            if op in ("==", "="):
                return a_num == e_num, False
            if op == "!=":
                return a_num != e_num, False
        except (TypeError, ValueError):
            a_str = str(actual).strip().lower()
            e_str = str(expected).strip().lower()
            if op in ("==", "="):
                return a_str == e_str, False
            if op == "!=":
                return a_str != e_str, False
            return False, True

    if op == "between" and isinstance(expected, (list, tuple)) and len(expected) == 2:
        try:
            a_num = float(actual)
            return float(expected[0]) <= a_num <= float(expected[1]), False
        except (TypeError, ValueError):
            return False, True

    if op == "in" and isinstance(expected, (list, tuple, set)):
        a_low = str(actual).strip().lower()
        return any(a_low == str(x).strip().lower() for x in expected), False

    if op == "not_in" and isinstance(expected, (list, tuple, set)):
        a_low = str(actual).strip().lower()
        return all(a_low != str(x).strip().lower() for x in expected), False

    if op == "contains":
        if isinstance(actual, list):
            e_low = normalize_skill_name(str(expected)).lower()
            return any(normalize_skill_name(str(x)).lower() == e_low or e_low in str(x).lower() for x in actual), False
        return str(expected).strip().lower() in str(actual).strip().lower(), False

    if op == "not_contains":
        matched, unk = _compare(actual, "contains", expected)
        return (not matched if not unk else False), unk

    return False, True


def evaluate_condition_tree(
    s: Student,
    cond: Dict[str, Any],
    dept_map: Dict[int, str],
    sec_map: Dict[int, str],
    policy: Optional[PlacementPolicy],
) -> Tuple[bool, bool, Optional[str]]:
    """Evaluate a condition or logical group (AND/OR). Returns (matched, is_unknown, note)."""
    logic = str(cond.get("logic") or "").upper()
    if logic in ("AND", "OR") and isinstance(cond.get("conditions"), list):
        sub_results = [
            evaluate_condition_tree(s, c, dept_map, sec_map, policy) for c in cond["conditions"]
        ]
        if logic == "AND":
            if any(not m and not u for m, u, _ in sub_results):
                return False, False, None
            if any(u for _, u, _ in sub_results):
                return False, True, "Missing required field(s)"
            return True, False, None
        else:  # OR
            if any(m for m, _, _ in sub_results):
                return True, False, None
            if any(u for _, u, _ in sub_results):
                return False, True, "Missing field(s) in OR branch"
            return False, False, None

    field = str(cond.get("field") or "").strip()
    op = str(cond.get("op") or "==").strip().lower()
    val = cond.get("value")
    if field not in SUPPORTED_STUDENT_FIELDS:
        return False, True, f"Unsupported field '{field}'"

    actual, conv_note = _student_field_value(s, field, dept_map, sec_map, policy)
    matched, is_unk = _compare(actual, op, val)
    return matched, is_unk, conv_note


def evaluate_skill_evidence(
    db: Session,
    s: Student,
    required_terms: List[str],
) -> Dict[str, Any]:
    """Evaluate technical/semantic evidence for a student without fabricating proficiency."""
    if not required_terms:
        return {"status": "not_requested", "matched": [], "missing": [], "evidence": []}

    has_any_tech_data = bool(
        s.technical_skills or s.programming_languages or s.frameworks or s.tools_technologies or s.projects or s.internships
    )
    if not has_any_tech_data:
        return {
            "status": "insufficient_information",
            "matched": [],
            "missing": list(required_terms),
            "evidence": [],
        }

    docs = (
        db.query(StudentDocument)
        .filter(StudentDocument.student_id == s.id, StudentDocument.is_latest == True, StudentDocument.parse_status == "parsed")
        .all()
    )
    doc_snippets: List[Dict[str, str]] = []
    for d in docs:
        doc_snippets.extend(d.evidence_snippets or [])

    all_listed = {
        normalize_skill_name(x).lower()
        for x in (list(s.technical_skills or []) + list(s.programming_languages or []) + list(s.frameworks or []) + list(s.tools_technologies or []))
    }
    projects = list(s.projects or [])
    internships = list(s.internships or [])

    matched: List[str] = []
    missing: List[str] = []
    evidence: List[Dict[str, str]] = []

    for term in required_terms:
        norm_term = normalize_skill_name(term)
        t_low = norm_term.lower()
        found_ev: List[Dict[str, str]] = []

        # 1. Check project descriptions & inferred domains
        for p in projects:
            blob = f"{p.get('title', '')} {p.get('description', '')} {' '.join(p.get('skills', []))} {' '.join(p.get('inferred_domains', []))}".lower()
            if t_low in blob or any(
                t_low in dom.lower() and any(tr in blob for tr in triggers)
                for dom, triggers, _ in SEMANTIC_EVIDENCE_RULES
            ):
                found_ev.append({
                    "skill": norm_term,
                    "evidence_type": "project_supported",
                    "excerpt": str(p.get("description") or p.get("title") or "")[:160],
                    "source": str(p.get("source") or "project"),
                })

        # 2. Check internships
        for intern in internships:
            blob = f"{intern.get('summary', '')} {' '.join(intern.get('skills', []))}".lower()
            if t_low in blob:
                found_ev.append({
                    "skill": norm_term,
                    "evidence_type": "internship_supported",
                    "excerpt": str(intern.get("summary") or "")[:160],
                    "source": str(intern.get("source") or "internship"),
                })

        # 3. Check resume evidence snippets
        for sn in doc_snippets:
            if norm_term.lower() == str(sn.get("skill") or "").lower():
                found_ev.append(sn)

        # 4. Self-reported skill list
        if not found_ev and t_low in all_listed:
            found_ev.append({
                "skill": norm_term,
                "evidence_type": "self_reported",
                "excerpt": "Listed in student skill profile",
                "source": "student_profile",
            })

        if found_ev:
            matched.append(norm_term)
            evidence.extend(found_ev[:2])
        else:
            missing.append(norm_term)

    if len(matched) == len(required_terms):
        status = "relevant_evidence_found"
    elif matched:
        status = "partial_evidence_found"
    else:
        status = "no_supporting_evidence"

    return {
        "status": status,
        "matched": matched,
        "missing": missing,
        "evidence": evidence,
    }


def query_and_evaluate_students(
    db: Session,
    *,
    department_id: Optional[int] = None,
    section_ids: Optional[List[int]] = None,
    mandatory_conditions: Optional[List[Dict[str, Any]]] = None,
    preferred_conditions: Optional[List[Dict[str, Any]]] = None,
    required_skills: Optional[List[str]] = None,
    preferred_skills: Optional[List[str]] = None,
    requested_columns: Optional[List[str]] = None,
    classification_mode: str = "",
    sort_by: Optional[str] = None,
    sort_desc: bool = True,
    include_confidential: bool = False,
    allow_synthetic: bool = False,
    evaluate_placement: bool = False,
    company_placed_allowed: Optional[bool] = None,
    company_upgrade_allowed: Optional[bool] = None,
    incoming_min_lpa: Optional[float] = None,
    incoming_max_lpa: Optional[float] = None,
    incoming_currency: str = "INR",
    incoming_opportunity_type: str = "full_time",
    unplaced_only: bool = False,
    upgrade_only: bool = False,
) -> Dict[str, Any]:
    """Deterministically filter, evaluate, classify, deduplicate, and project student records."""
    dept_map, sec_map = _dept_section_maps(db)
    policy = _get_active_policy(db, department_id)

    q = db.query(Student)
    if not allow_synthetic:
        q = q.filter(Student.is_synthetic == False)
    if department_id is not None:
        q = q.filter(Student.department_id == department_id)
    if section_ids:
        q = q.filter(Student.section_id.in_(section_ids))

    candidates = deduplicate_student_records(q.order_by(Student.register_number).all())
    open_conflicts_by_sid: Dict[int, List[str]] = {}
    for c in db.query(StudentConflict).filter(StudentConflict.status == "open").all():
        if c.student_id:
            open_conflicts_by_sid.setdefault(c.student_id, []).append(f"{c.field_name}: {c.existing_value} vs {c.incoming_value}")

    # Validate requested columns without inventing unsupported ones
    cols_input = requested_columns or list(DEFAULT_COLUMNS)
    unsupported_columns = [c for c in cols_input if c not in SUPPORTED_STUDENT_FIELDS]
    blocked_columns = [c for c in cols_input if c in CONFIDENTIAL_FIELDS and not include_confidential]
    valid_columns = [
        c for c in cols_input
        if c in SUPPORTED_STUDENT_FIELDS and (include_confidential or c not in CONFIDENTIAL_FIELDS)
    ]
    if "register_number" not in valid_columns:
        valid_columns = ["register_number", *valid_columns]

    matched_rows: List[Dict[str, Any]] = []
    review_required_rows: List[Dict[str, Any]] = []
    excluded_count = 0
    policy_notes: List[str] = []
    if policy:
        policy_notes.append(f"Active policy: {policy.name}")

    for s in candidates:
        all_mand_ok = True
        has_unknown_mand = False
        notes: List[str] = []

        for cond in mandatory_conditions or []:
            ok, unk, note = evaluate_condition_tree(s, cond, dept_map, sec_map, policy)
            if note and note not in policy_notes:
                policy_notes.append(note)
            if unk:
                has_unknown_mand = True
                notes.append(f"Unknown: {cond.get('field', 'condition')}")
            elif not ok:
                all_mand_ok = False
                break

        if not all_mand_ok:
            excluded_count += 1
            continue

        # Skill evidence evaluation (mandatory required_skills)
        skill_eval = evaluate_skill_evidence(db, s, required_skills or [])
        pref_skill_eval = evaluate_skill_evidence(db, s, preferred_skills or [])

        if required_skills and skill_eval["status"] == "no_supporting_evidence":
            excluded_count += 1
            continue

        # Placement status, offer-limit, and package-upgrade evaluation (only when requested or company JD)
        pl_eval: Optional[Dict[str, Any]] = None
        if evaluate_placement or unplaced_only or upgrade_only or company_placed_allowed is not None or incoming_min_lpa is not None:
            pl_eval = evaluate_student_placement_eligibility(
                db,
                s,
                policy=policy,
                company_placed_allowed=company_placed_allowed,
                company_upgrade_allowed=company_upgrade_allowed,
                incoming_min_lpa=incoming_min_lpa,
                incoming_max_lpa=incoming_max_lpa,
                incoming_currency=incoming_currency,
                incoming_opportunity_type=incoming_opportunity_type,
                unplaced_only_requested=unplaced_only,
                upgrade_only_requested=upgrade_only,
            )
            if not pl_eval["eligible"] and not pl_eval.get("requires_verification"):
                excluded_count += 1
                continue

        # Preferred conditions (never exclude, only annotate)
        pref_hits = 0
        for pcond in preferred_conditions or []:
            ok, _, _ = evaluate_condition_tree(s, pcond, dept_map, sec_map, policy)
            if ok:
                pref_hits += 1

        # Determine transparent eligibility & classification
        if s.id in open_conflicts_by_sid:
            elig_status = "Conflicting information requiring review"
        elif pl_eval and pl_eval.get("requires_verification"):
            elig_status = pl_eval["category"]
        elif has_unknown_mand or (required_skills and skill_eval["status"] == "insufficient_information"):
            elig_status = "Insufficient information"
        elif pl_eval:
            elig_status = pl_eval["category"]
        elif required_skills and skill_eval["status"] == "partial_evidence_found":
            elig_status = "Partial technical evidence found"
        elif required_skills and skill_eval["status"] == "relevant_evidence_found":
            elig_status = "Relevant technical evidence found"
        else:
            elig_status = "Mandatory eligibility conditions satisfied"

        # Build projected row
        row: Dict[str, Any] = {"_student_id": s.id}
        for col in valid_columns:
            if col == "eligibility_status":
                row[col] = elig_status
            elif col == "evidence_summary":
                row[col] = skill_eval["evidence"] or pref_skill_eval["evidence"]
            elif col == "classification_group":
                if classification_mode == "placement_status":
                    row[col] = s.placement_status
                elif classification_mode == "department":
                    row[col] = dept_map.get(s.department_id or -1, "Unknown")
                else:
                    row[col] = elig_status
            elif col in (
                "existing_companies",
                "existing_packages_lpa",
                "highest_active_lpa",
                "package_improvement_lpa",
                "active_offer_count",
                "remaining_offer_capacity",
            ):
                if pl_eval is None:
                    pl_eval = evaluate_student_placement_eligibility(db, s, policy=policy, incoming_min_lpa=incoming_min_lpa)
                row[col] = pl_eval.get(col)
            elif col == "incoming_package_lpa":
                row[col] = incoming_min_lpa
            elif col == "placement_eligibility_status":
                if pl_eval is None:
                    pl_eval = evaluate_student_placement_eligibility(db, s, policy=policy, incoming_min_lpa=incoming_min_lpa)
                row[col] = pl_eval.get("category")
            elif col == "placement_eligibility_explanation":
                if pl_eval is None:
                    pl_eval = evaluate_student_placement_eligibility(db, s, policy=policy, incoming_min_lpa=incoming_min_lpa)
                row[col] = pl_eval.get("explanation")
            else:
                val, _ = _student_field_value(s, col, dept_map, sec_map, policy)
                row[col] = val

        row["_pref_score"] = pref_hits + len(pref_skill_eval["matched"])
        row["_eligibility_status"] = elig_status
        row["_conflicts"] = open_conflicts_by_sid.get(s.id, [])

        row = redact_confidential_fields(row, include_confidential=include_confidential)

        if (
            has_unknown_mand
            or (required_skills and skill_eval["status"] == "insufficient_information")
            or s.id in open_conflicts_by_sid
            or (pl_eval and pl_eval.get("requires_verification"))
        ):
            review_required_rows.append(row)
        else:
            matched_rows.append(row)

    # Sort deterministically
    if sort_by and sort_by in valid_columns:
        matched_rows.sort(
            key=lambda r: (r.get(sort_by) is None, r.get(sort_by) or 0),
            reverse=sort_desc,
        )
    else:
        matched_rows.sort(key=lambda r: (-r.get("_pref_score", 0), str(r.get("register_number", ""))))

    # Clean internal keys for output while keeping canonical student_id list
    confirmed_ids = [r["_student_id"] for r in matched_rows]
    review_ids = [r["_student_id"] for r in review_required_rows]

    def _clean(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        out = []
        for r in rows:
            out.append({k: v for k, v in r.items() if not k.startswith("_")})
        return out

    return {
        "columns": valid_columns,
        "unsupported_columns": unsupported_columns,
        "blocked_confidential_columns": blocked_columns,
        "rows": _clean(matched_rows),
        "review_required_rows": _clean(review_required_rows),
        "confirmed_student_ids": confirmed_ids,
        "review_student_ids": review_ids,
        "total_candidates": len(candidates),
        "matched_count": len(matched_rows),
        "review_required_count": len(review_required_rows),
        "excluded_count": excluded_count,
        "policy_notes": policy_notes,
        "dataset_version_hash": compute_dataset_version_hash(db),
    }


def evaluate_company_requirement_fit(
    db: Session,
    req: CompanyRequirement,
    *,
    department_id: Optional[int] = None,
    section_ids: Optional[List[int]] = None,
    include_confidential: bool = False,
    allow_synthetic: bool = False,
    evaluate_placement: bool = False,
    company_placed_allowed: Optional[bool] = None,
    company_upgrade_allowed: Optional[bool] = None,
    incoming_min_lpa: Optional[float] = None,
    incoming_max_lpa: Optional[float] = None,
    incoming_currency: str = "INR",
    incoming_opportunity_type: str = "full_time",
    unplaced_only: bool = False,
    upgrade_only: bool = False,
) -> Dict[str, Any]:
    """Evaluate all students in scope against a CompanyRequirement."""
    mandatory: List[Dict[str, Any]] = []
    if req.min_cgpa is not None:
        mandatory.append({"field": "cgpa", "op": ">=", "value": req.min_cgpa})
    if req.min_percentage is not None:
        mandatory.append({"field": "academic_percentage", "op": ">=", "value": req.min_percentage})
    if req.max_standing_arrears is not None:
        mandatory.append({"field": "standing_arrears", "op": "<=", "value": req.max_standing_arrears})
    if req.allow_history_of_arrears is False:
        mandatory.append({"field": "history_of_arrears", "op": "==", "value": 0})
    if req.graduation_batch:
        mandatory.append({"field": "graduation_batch", "op": "==", "value": req.graduation_batch})
    if req.eligible_departments:
        mandatory.append({"field": "department", "op": "in", "value": req.eligible_departments})

    cols = [
        "register_number",
        "name",
        "department",
        "section",
        "cgpa",
        "academic_percentage",
        "standing_arrears",
        "placement_status",
        "existing_companies",
        "highest_active_lpa",
        "technical_skills",
        "eligibility_status",
        "placement_eligibility_explanation",
        "evidence_summary",
    ]
    res = query_and_evaluate_students(
        db,
        department_id=department_id,
        section_ids=section_ids,
        mandatory_conditions=mandatory,
        required_skills=list(req.mandatory_skills or []),
        preferred_skills=list(req.preferred_skills or []),
        requested_columns=cols,
        include_confidential=include_confidential,
        allow_synthetic=allow_synthetic,
        evaluate_placement=True,
        company_placed_allowed=req.placed_students_allowed,
        company_upgrade_allowed=req.upgrade_allowed,
        incoming_min_lpa=req.compensation_min_lpa,
        incoming_max_lpa=req.compensation_max_lpa,
        incoming_currency=req.compensation_currency or "INR",
        incoming_opportunity_type=req.opportunity_type or "full_time",
    )
    res["company_requirement"] = {
        "id": req.id,
        "company_name": req.company_name,
        "role": req.role,
        "opportunity_type": req.opportunity_type,
        "compensation_raw": req.compensation_raw,
        "compensation_min_lpa": req.compensation_min_lpa,
        "compensation_max_lpa": req.compensation_max_lpa,
        "placed_students_allowed": req.placed_students_allowed,
        "upgrade_allowed": req.upgrade_allowed,
        "administrative_notes": req.administrative_notes,
        "ambiguities": req.ambiguities,
        "conflicts": req.conflicts,
        "mandatory_conditions": mandatory,
        "mandatory_skills": req.mandatory_skills,
        "preferred_skills": req.preferred_skills,
    }
    return res
