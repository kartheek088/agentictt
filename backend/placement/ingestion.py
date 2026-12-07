"""Deterministic Excel/CSV student data ingestion, mapping, preview, and idempotent upsert."""

from __future__ import annotations

import csv
import io
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import openpyxl
from sqlalchemy.orm import Session

from backend.placement.models import Student
from backend.placement.deduplication import (
    compute_dataset_version_hash,
    deduplicate_skills,
    normalize_register_number,
    record_conflict,
)
from backend.placement.security import record_audit, validate_upload

# Canonical field -> recognized header synonyms (lowercase, alphanumeric/spaces)
FIELD_SYNONYMS: Dict[str, List[str]] = {
    "register_number": [
        "register number", "reg no", "regno", "register no", "registration number",
        "roll no", "roll number", "usn", "student id", "reg_no", "register_number",
    ],
    "name": ["name", "student name", "full name", "candidate name"],
    "department": ["department", "dept", "branch", "programme", "program"],
    "section": ["section", "sec", "class", "class section"],
    "academic_year": ["academic year", "ay", "year"],
    "graduation_batch": ["graduation batch", "batch", "passout year", "passing year", "grad year"],
    "semester": ["semester", "sem", "current semester"],
    "cgpa": ["cgpa", "gpa", "overall cgpa", "current cgpa"],
    "academic_percentage": [
        "percentage", "academic percentage", "aggregate", "aggregate percentage",
        "overall percentage", "ug percentage", "marks percentage",
    ],
    "tenth_percentage": ["10th", "10th %", "10th percentage", "sslc", "sslc %", "class 10"],
    "twelfth_percentage": ["12th", "12th %", "12th percentage", "hsc", "hsc %", "class 12"],
    "standing_arrears": [
        "standing arrears", "current arrears", "active arrears", "arrears",
        "standing arrear", "backlogs", "current backlogs",
    ],
    "history_of_arrears": [
        "history of arrears", "arrear history", "total arrears", "past arrears",
        "history arrears", "total backlogs",
    ],
    "placement_status": ["placement status", "status", "placed status", "eligibility status"],
    "placed_company": ["placed company", "company", "offer company"],
    "email": ["email", "email id", "mail", "e-mail", "college email"],
    "phone": ["phone", "mobile", "phone number", "mobile number", "contact"],
    "linkedin_url": ["linkedin", "linkedin url", "linkedin profile"],
    "github_username": ["github", "github username", "github url", "github profile"],
    "portfolio_url": ["portfolio", "portfolio url", "website"],
    "technical_skills": ["skills", "technical skills", "tech stack", "technologies"],
    "programming_languages": ["programming languages", "languages", "coding languages"],
}

ACADEMIC_CONFLICT_FIELDS = (
    "cgpa",
    "academic_percentage",
    "tenth_percentage",
    "twelfth_percentage",
    "standing_arrears",
    "history_of_arrears",
)


def _norm_header(h: Any) -> str:
    s = str(h or "").strip().lower()
    s = re.sub(r"[_\-/]+", " ", s)
    s = re.sub(r"[^a-z0-9 %]+", "", s)
    return re.sub(r"\s+", " ", s).strip()


def _auto_map_columns(headers: List[str]) -> Tuple[Dict[str, str], List[str]]:
    """Map source headers -> canonical field names; return (mapping, unmapped_headers)."""
    mapping: Dict[str, str] = {}
    used_fields: set[str] = set()
    unmapped: List[str] = []

    for h in headers:
        nh = _norm_header(h)
        if not nh:
            continue
        matched_field: Optional[str] = None
        # Exact synonym match first
        for field, syns in FIELD_SYNONYMS.items():
            if field in used_fields:
                continue
            if nh in syns or nh == field.replace("_", " "):
                matched_field = field
                break
        # Substring fallback for clear headers like "UG CGPA (Upto 6th Sem)"
        if not matched_field:
            for field, syns in FIELD_SYNONYMS.items():
                if field in used_fields:
                    continue
                if any(s in nh for s in syns if len(s) >= 4):
                    matched_field = field
                    break
        if matched_field:
            mapping[h] = matched_field
            used_fields.add(matched_field)
        else:
            unmapped.append(h)

    return mapping, unmapped


def parse_tabular_bytes(filename: str, content: bytes) -> Tuple[List[str], List[Dict[str, Any]]]:
    """Parse CSV or XLSX bytes into (headers, row_dicts)."""
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext == ".csv":
        text = content.decode("utf-8-sig", errors="replace")
        reader = csv.reader(io.StringIO(text))
        all_rows = [r for r in reader if any(str(c).strip() for c in r)]
    elif ext in (".xlsx", ".xls"):
        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True, read_only=True)
        ws = wb.active
        all_rows = []
        for row in ws.iter_rows(values_only=True):
            if any(c is not None and str(c).strip() != "" for c in row):
                all_rows.append(["" if c is None else c for c in row])
        wb.close()
    else:
        raise ValueError(f"Unsupported tabular format: {ext}")

    if not all_rows:
        return [], []

    # Detect header row (first row with >= 2 non-empty cells)
    header_idx = 0
    for idx, row in enumerate(all_rows[:10]):
        non_empty = sum(1 for c in row if str(c).strip())
        if non_empty >= 2:
            header_idx = idx
            break

    raw_headers = [str(c).strip() or f"Column_{i+1}" for i, c in enumerate(all_rows[header_idx])]
    rows: List[Dict[str, Any]] = []
    for raw_r in all_rows[header_idx + 1 :]:
        row_dict: Dict[str, Any] = {}
        has_val = False
        for idx, h in enumerate(raw_headers):
            val = raw_r[idx] if idx < len(raw_r) else ""
            if val is not None and str(val).strip() != "":
                has_val = True
            row_dict[h] = val
        if has_val:
            rows.append(row_dict)
    return raw_headers, rows


def _parse_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip().replace("%", "")
    if not s or s.lower() in {"na", "n/a", "nil", "none", "-", "null"}:
        return None
    try:
        return round(float(s), 4)
    except ValueError:
        return None


def _parse_int(val: Any) -> Optional[int]:
    if val is None:
        return None
    s = str(val).strip().lower()
    if not s or s in {"na", "n/a", "null", "-"}:
        return None
    if s in {"nil", "none", "no", "zero"}:
        return 0
    try:
        return int(float(s))
    except ValueError:
        return None


def _extract_github_username(val: Any) -> str:
    s = str(val or "").strip()
    if not s:
        return ""
    m = re.search(r"github\.com/([A-Za-z0-9-]+)", s)
    if m:
        return m.group(1)
    return s.lstrip("@").split("/")[0]


def _normalize_row(
    raw_row: Dict[str, Any],
    mapping: Dict[str, str],
) -> Dict[str, Any]:
    """Convert raw spreadsheet row into canonical student field dict (never fabricates missing fields)."""
    out: Dict[str, Any] = {}
    extra: Dict[str, Any] = {}

    for src_col, val in raw_row.items():
        if val is None or str(val).strip() == "":
            continue
        target = mapping.get(src_col)
        if not target:
            extra[src_col] = str(val).strip()
            continue

        if target == "register_number":
            out[target] = normalize_register_number(str(val))
        elif target in ("cgpa", "academic_percentage", "tenth_percentage", "twelfth_percentage"):
            parsed = _parse_float(val)
            if parsed is not None:
                out[target] = parsed
        elif target in ("standing_arrears", "history_of_arrears", "semester"):
            parsed_i = _parse_int(val)
            if parsed_i is not None:
                out[target] = parsed_i
        elif target in ("technical_skills", "programming_languages"):
            parts = [p.strip() for p in re.split(r"[,;/|]+", str(val)) if p.strip()]
            out[target] = deduplicate_skills(parts)
        elif target == "github_username":
            out[target] = _extract_github_username(val)
        elif target == "placement_status":
            s = str(val).strip().lower()
            if s in {"placed", "selected", "offer", "yes"}:
                out[target] = "placed"
            elif s in {"unplaced", "not placed", "eligible", "no"}:
                out[target] = "unplaced"
            elif "opt" in s:
                out[target] = "opted_out"
            else:
                out[target] = s
        else:
            out[target] = str(val).strip()

    if extra:
        out["extra_fields"] = extra
    return out


def _resolve_dept_and_section_unused() -> None:
    return None


def preview_student_import(
    db: Session,
    filename: str,
    content: bytes,
    custom_mapping: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Inspect uploaded spreadsheet, map columns, detect duplicates and conflicts without mutating DB."""
    err = validate_upload(filename, content)
    if err:
        raise ValueError(err)

    headers, raw_rows = parse_tabular_bytes(filename, content)
    if not headers or not raw_rows:
        raise ValueError("No tabular rows found in the uploaded file.")

    mapping, unmapped = _auto_map_columns(headers)
    if custom_mapping:
        for k, v in custom_mapping.items():
            if k in headers and v:
                mapping[k] = v
                if k in unmapped:
                    unmapped.remove(k)

    existing_by_reg: Dict[str, Student] = {
        normalize_register_number(s.register_number): s for s in db.query(Student).all()
    }
    existing_by_name: Dict[str, List[Student]] = {}
    for s in existing_by_reg.values():
        existing_by_name.setdefault(s.name.strip().lower(), []).append(s)

    seen_in_file: set[str] = set()
    seen_names_in_file: Dict[str, str] = {}
    to_add = 0
    to_update = 0
    unchanged = 0
    duplicate_rows_in_file: List[str] = []
    missing_identity_rows: int = 0
    conflicts_preview: List[Dict[str, Any]] = []
    sample_rows: List[Dict[str, Any]] = []

    for idx, raw_r in enumerate(raw_rows):
        norm = _normalize_row(raw_r, mapping)
        reg = norm.get("register_number", "")
        name = norm.get("name", "")
        if not reg or not name:
            missing_identity_rows += 1
            continue

        if reg in seen_in_file:
            duplicate_rows_in_file.append(reg)
            continue
        seen_in_file.add(reg)

        existing = existing_by_reg.get(reg)
        if not existing:
            to_add += 1
            # Check same-name different-register collision (never auto-merge)
            name_key = name.strip().lower()
            name_matches = existing_by_name.get(name_key, [])
            for nm in name_matches:
                conflicts_preview.append({
                    "register_number": reg,
                    "type": "duplicate_name",
                    "field": "name",
                    "existing": f"{nm.name} ({nm.register_number})",
                    "incoming": f"{name} ({reg})",
                })
            if name_key in seen_names_in_file and seen_names_in_file[name_key] != reg:
                conflicts_preview.append({
                    "register_number": reg,
                    "type": "duplicate_name",
                    "field": "name",
                    "existing": f"{name} ({seen_names_in_file[name_key]})",
                    "incoming": f"{name} ({reg})",
                })
            seen_names_in_file[name_key] = reg
        else:
            row_changed = False
            for f in ACADEMIC_CONFLICT_FIELDS:
                if f in norm:
                    ex_v = getattr(existing, f)
                    in_v = norm[f]
                    if ex_v is not None and ex_v != in_v:
                        conflicts_preview.append({
                            "register_number": reg,
                            "type": "academic_mismatch",
                            "field": f,
                            "existing": ex_v,
                            "incoming": in_v,
                        })
                    elif ex_v is None and in_v is not None:
                        row_changed = True
            for f in ("placement_status", "placed_company", "email", "phone", "linkedin_url", "github_username", "graduation_batch"):
                if f in norm and norm[f] != getattr(existing, f, ""):
                    row_changed = True
            if row_changed:
                to_update += 1
            else:
                unchanged += 1

        if len(sample_rows) < 8:
            sample_rows.append(norm)

    return {
        "filename": filename,
        "total_rows": len(raw_rows),
        "headers": headers,
        "mapping": mapping,
        "unmapped_headers": unmapped,
        "summary": {
            "to_add": to_add,
            "to_update": to_update,
            "unchanged": unchanged,
            "duplicate_rows_in_file": len(duplicate_rows_in_file),
            "missing_identity_rows": missing_identity_rows,
            "conflicts_detected": len(conflicts_preview),
        },
        "duplicate_register_numbers": duplicate_rows_in_file[:25],
        "conflicts_preview": conflicts_preview[:25],
        "sample_rows": sample_rows,
    }


def confirm_student_import(
    db: Session,
    filename: str,
    content: bytes,
    custom_mapping: Optional[Dict[str, str]] = None,
    source_label: Optional[str] = None,
    actor: str = "faculty",
) -> Dict[str, Any]:
    """Idempotently upsert canonical student records; flag conflicts instead of silently overwriting."""
    err = validate_upload(filename, content)
    if err:
        raise ValueError(err)

    headers, raw_rows = parse_tabular_bytes(filename, content)
    if not headers or not raw_rows:
        raise ValueError("No tabular rows found in the uploaded file.")

    mapping, _ = _auto_map_columns(headers)
    if custom_mapping:
        for k, v in custom_mapping.items():
            if k in headers and v:
                mapping[k] = v

    source_ref = source_label or f"import:{filename}"
    existing_by_reg: Dict[str, Student] = {
        normalize_register_number(s.register_number): s for s in db.query(Student).all()
    }
    existing_by_name: Dict[str, List[Student]] = {}
    for s in existing_by_reg.values():
        existing_by_name.setdefault(s.name.strip().lower(), []).append(s)

    seen_in_file: set[str] = set()
    added = 0
    updated = 0
    unchanged = 0
    duplicate_rows_skipped = 0
    conflicts_flagged = 0

    for raw_r in raw_rows:
        norm = _normalize_row(raw_r, mapping)
        reg = norm.get("register_number", "")
        name = norm.get("name", "")
        if not reg or not name:
            continue

        if reg in seen_in_file:
            duplicate_rows_skipped += 1
            continue
        seen_in_file.add(reg)

        dept_code = norm.get("department", "").strip()
        sec_name = norm.get("section", "").strip()

        existing = existing_by_reg.get(reg)
        if not existing:
            student = Student(
                register_number=reg,
                name=name,
                department_code=dept_code,
                section_name=sec_name,
                academic_year=norm.get("academic_year", ""),
                graduation_batch=norm.get("graduation_batch", ""),
                semester=norm.get("semester"),
                cgpa=norm.get("cgpa"),
                academic_percentage=norm.get("academic_percentage"),
                tenth_percentage=norm.get("tenth_percentage"),
                twelfth_percentage=norm.get("twelfth_percentage"),
                standing_arrears=norm.get("standing_arrears"),
                history_of_arrears=norm.get("history_of_arrears"),
                placement_status=norm.get("placement_status", "unplaced"),
                placed_company=norm.get("placed_company", ""),
                email=norm.get("email", ""),
                phone=norm.get("phone", ""),
                linkedin_url=norm.get("linkedin_url", ""),
                github_username=norm.get("github_username", ""),
                portfolio_url=norm.get("portfolio_url", ""),
                technical_skills=norm.get("technical_skills", []),
                programming_languages=norm.get("programming_languages", []),
                extra_fields=norm.get("extra_fields", {}),
                source_metadata={"academic_source": source_ref, "imported_at": datetime.now(timezone.utc).isoformat()},
                verification_status="imported",
                conflict_status="clean",
            )
            db.add(student)
            db.flush()
            existing_by_reg[reg] = student
            added += 1

            # Flag same-name different-register collision for review (never auto-merge)
            for nm in existing_by_name.get(name.strip().lower(), []):
                if nm.register_number != reg:
                    record_conflict(
                        db,
                        student_id=student.id,
                        register_number=reg,
                        conflict_type="duplicate_name",
                        field_name="name",
                        existing_value=f"{nm.name} ({nm.register_number})",
                        incoming_value=f"{name} ({reg})",
                        existing_source=str((nm.source_metadata or {}).get("academic_source", "existing")),
                        incoming_source=source_ref,
                    )
                    student.conflict_status = "has_conflicts"
                    conflicts_flagged += 1
            existing_by_name.setdefault(name.strip().lower(), []).append(student)
        else:
            changed = False
            if existing.name.strip().lower() != name.strip().lower():
                record_conflict(
                    db,
                    student_id=existing.id,
                    register_number=reg,
                    conflict_type="identity_ambiguous",
                    field_name="name",
                    existing_value=existing.name,
                    incoming_value=name,
                    existing_source=str((existing.source_metadata or {}).get("academic_source", "existing")),
                    incoming_source=source_ref,
                )
                existing.conflict_status = "has_conflicts"
                conflicts_flagged += 1

            # Academic fields: fill missing values, flag mismatches without overwriting
            for f in ACADEMIC_CONFLICT_FIELDS:
                if f in norm:
                    ex_v = getattr(existing, f)
                    in_v = norm[f]
                    if ex_v is None and in_v is not None:
                        setattr(existing, f, in_v)
                        changed = True
                    elif ex_v is not None and in_v is not None and ex_v != in_v:
                        record_conflict(
                            db,
                            student_id=existing.id,
                            register_number=reg,
                            conflict_type="academic_mismatch",
                            field_name=f,
                            existing_value=ex_v,
                            incoming_value=in_v,
                            existing_source=str((existing.source_metadata or {}).get("academic_source", "existing")),
                            incoming_source=source_ref,
                        )
                        existing.conflict_status = "has_conflicts"
                        conflicts_flagged += 1

            if dept_code and not existing.department_code:
                existing.department_code = dept_code
                changed = True
            if sec_name and not existing.section_name:
                existing.section_name = sec_name
                changed = True

            for f in ("academic_year", "graduation_batch", "placement_status", "placed_company", "email", "phone", "linkedin_url", "github_username", "portfolio_url"):
                if f in norm and norm[f] and norm[f] != getattr(existing, f, ""):
                    setattr(existing, f, norm[f])
                    changed = True

            if "technical_skills" in norm:
                merged_skills = deduplicate_skills(list(existing.technical_skills or []) + norm["technical_skills"])
                if merged_skills != list(existing.technical_skills or []):
                    existing.technical_skills = merged_skills
                    changed = True
            if "programming_languages" in norm:
                merged_langs = deduplicate_skills(list(existing.programming_languages or []) + norm["programming_languages"])
                if merged_langs != list(existing.programming_languages or []):
                    existing.programming_languages = merged_langs
                    changed = True
            if "extra_fields" in norm:
                merged_extra = dict(existing.extra_fields or {})
                merged_extra.update(norm["extra_fields"])
                if merged_extra != dict(existing.extra_fields or {}):
                    existing.extra_fields = merged_extra
                    changed = True

            if changed:
                existing.updated_at = datetime.now(timezone.utc)
                updated += 1
            else:
                unchanged += 1

    record_audit(
        db,
        actor=actor,
        action="student_import",
        target_type="dataset",
        target_id=filename,
        details={
            "added": added,
            "updated": updated,
            "unchanged": unchanged,
            "duplicate_rows_skipped": duplicate_rows_skipped,
            "conflicts_flagged": conflicts_flagged,
        },
    )
    db.commit()
    return {
        "filename": filename,
        "added": added,
        "updated": updated,
        "unchanged": unchanged,
        "duplicate_rows_skipped": duplicate_rows_skipped,
        "conflicts_flagged": conflicts_flagged,
        "dataset_version_hash": compute_dataset_version_hash(db),
    }
