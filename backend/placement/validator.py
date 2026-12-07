"""Independent deterministic validator for Placement results and exports."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.placement.models import Student
from backend.placement.deduplication import compute_dataset_version_hash, normalize_register_number
from backend.placement.engine import (
    _dept_section_maps,
    _get_active_policy,
    evaluate_condition_tree,
)
from backend.placement.security import CONFIDENTIAL_FIELDS


def validate_placement_result(
    db: Session,
    *,
    rows: List[Dict[str, Any]],
    columns: List[str],
    mandatory_conditions: Optional[List[Dict[str, Any]]] = None,
    expected_dataset_hash: Optional[str] = None,
    include_confidential: bool = False,
    allow_synthetic: bool = False,
    department_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Independently verify uniqueness, grounding, mandatory conditions, permissions, and freshness."""
    errors: List[str] = []
    warnings: List[str] = []

    # 1. Freshness check
    current_hash = compute_dataset_version_hash(db)
    if expected_dataset_hash and expected_dataset_hash != current_hash:
        errors.append("Underlying student records have changed since this result was generated (stale dataset).")

    # 2. Column & confidential access check
    if not include_confidential:
        leaked = [c for c in columns if c in CONFIDENTIAL_FIELDS]
        if leaked:
            errors.append(f"Unauthorized confidential columns in output: {', '.join(leaked)}")

    # 3. Canonical uniqueness & DB grounding
    seen_regs: set[str] = set()
    dept_map, sec_map = _dept_section_maps(db)
    policy = _get_active_policy(db, department_id)

    db_students: Dict[str, Student] = {
        normalize_register_number(s.register_number): s for s in db.query(Student).all()
    }

    for idx, row in enumerate(rows):
        reg = normalize_register_number(str(row.get("register_number") or ""))
        if not reg:
            errors.append(f"Row {idx + 1} missing canonical register_number.")
            continue
        if reg in seen_regs:
            errors.append(f"Duplicate student identity detected in result: {reg}")
            continue
        seen_regs.add(reg)

        student = db_students.get(reg)
        if not student:
            errors.append(f"Ungrounded student record '{reg}' not found in institutional database.")
            continue
        if student.is_synthetic and not allow_synthetic:
            errors.append(f"Synthetic test record '{reg}' cannot appear in operational results.")
            continue
        if department_id is not None and student.department_id != department_id:
            errors.append(f"Scope violation: student '{reg}' belongs to another department.")
            continue

        for cond in mandatory_conditions or []:
            ok, unk, _ = evaluate_condition_tree(student, cond, dept_map, sec_map, policy)
            if unk or not ok:
                errors.append(
                    f"Student '{reg}' failed mandatory condition on '{cond.get('field', 'condition')}'."
                )

        if not include_confidential:
            for cf in CONFIDENTIAL_FIELDS:
                if cf in row:
                    errors.append(f"Confidential field '{cf}' leaked in row for '{reg}'.")

    if not rows:
        warnings.append("Result set is empty (0 matching students).")

    return {
        "is_valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "validated_row_count": len(rows),
        "unique_student_count": len(seen_regs),
        "dataset_version_hash": current_hash,
    }
