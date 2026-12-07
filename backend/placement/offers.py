"""Deterministic compensation normalization, multi-offer management, and upgrade eligibility."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from backend.placement.models import PlacementOffer, PlacementPolicy, Student
from backend.placement.deduplication import record_conflict
from backend.placement.security import record_audit

ACTIVE_OFFER_STATUSES = {"received", "accepted"}
INACTIVE_OFFER_STATUSES = {"declined", "withdrawn", "revoked"}


def normalize_offer_ctc_lpa(
    amount: Optional[float],
    period: str = "annual_lpa",
    currency: str = "INR",
) -> Optional[float]:
    """Deterministically normalize INR compensation to LPA. Non-INR returns None unless converted."""
    if amount is None:
        return None
    if (currency or "INR").upper() != "INR":
        return None
    p = (period or "annual_lpa").lower()
    if p == "annual_lpa":
        return round(float(amount), 4)
    if p == "annual_raw":
        return round(float(amount) / 100000.0, 4)
    if p == "monthly":
        return round((float(amount) * 12.0) / 100000.0, 4)
    return None


def extract_compensation_from_text(text: str) -> Dict[str, Any]:
    """Extract compensation range, currency, period, and opportunity type from unstructured text."""
    low = (text or "").lower()
    out: Dict[str, Any] = {
        "opportunity_type": "unknown",
        "compensation_raw": "",
        "compensation_min_lpa": None,
        "compensation_max_lpa": None,
        "compensation_currency": "INR",
        "compensation_period": "unknown",
        "stipend_monthly": None,
        "ambiguities": [],
    }

    is_intern = any(w in low for w in ("internship", "intern ", "internships", "stipend"))
    has_ppo = "ppo" in low or "pre-placement" in low or "full time" in low or "full-time" in low or "ctc" in low
    if is_intern and has_ppo:
        out["opportunity_type"] = "internship_ppo"
    elif is_intern:
        out["opportunity_type"] = "internship"
    elif any(w in low for w in ("ctc", "lpa", "full-time", "full time", "package", "per annum", "p.a.")):
        out["opportunity_type"] = "full_time"

    # Stipend extraction (kept separate from full-time annual CTC)
    stip_m = re.search(
        r"(?i)stipend\s*[:\-]?\s*(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d+)?)\s*(k)?\s*(?:/\s*month|per\s*month|pm|p\.m\.)?",
        text,
    )
    if stip_m:
        val = float(stip_m.group(1).replace(",", ""))
        if stip_m.group(2):
            val *= 1000.0
        out["stipend_monthly"] = round(val, 2)
        out["compensation_raw"] = stip_m.group(0).strip()

    # LPA range or single LPA value: e.g. "4.5 - 6.5 LPA" or "6 LPA"
    lpa_range = re.search(
        r"(?i)(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d+)?)\s*(?:-|to|–)\s*(\d+(?:\.\d+)?)\s*lpa\b",
        text,
    )
    lpa_single = re.search(
        r"(?i)(?:ctc|package|salary|compensation|offer)?\s*[:\-]?\s*(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d+)?)\s*lpa\b",
        text,
    )
    if lpa_range:
        lo, hi = float(lpa_range.group(1)), float(lpa_range.group(2))
        out["compensation_min_lpa"] = min(lo, hi)
        out["compensation_max_lpa"] = max(lo, hi)
        out["compensation_period"] = "annual_lpa"
        out["compensation_raw"] = lpa_range.group(0).strip()
    elif lpa_single:
        val = float(lpa_single.group(1))
        out["compensation_min_lpa"] = val
        out["compensation_max_lpa"] = val
        out["compensation_period"] = "annual_lpa"
        out["compensation_raw"] = lpa_single.group(0).strip()
    else:
        # Monthly salary (non-stipend)
        mon_m = re.search(
            r"(?i)(?:salary|pay|compensation)\s*[:\-]?\s*(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d+)?)\s*(k)?\s*(?:/\s*month|per\s*month|pm)\b",
            text,
        )
        if mon_m:
            val = float(mon_m.group(1).replace(",", ""))
            if mon_m.group(2):
                val *= 1000.0
            lpa = normalize_offer_ctc_lpa(val, "monthly", "INR")
            out["compensation_min_lpa"] = lpa
            out["compensation_max_lpa"] = lpa
            out["compensation_period"] = "monthly"
            out["compensation_raw"] = mon_m.group(0).strip()

    if out["compensation_min_lpa"] is not None and out["compensation_max_lpa"] is not None:
        if out["compensation_min_lpa"] != out["compensation_max_lpa"]:
            out["ambiguities"].append(
                f"Compensation is a range ({out['compensation_min_lpa']}–{out['compensation_max_lpa']} LPA); upgrade eligibility in the overlap depends on final offer."
            )

    if out["opportunity_type"] == "internship_ppo" and out["compensation_min_lpa"] is not None:
        out["ambiguities"].append("PPO compensation is conditional on internship conversion.")

    return out


def compute_offer_uid(
    student_id: int,
    company_name: str,
    job_role: str = "",
    drive_id: str = "",
    offer_date: str = "",
) -> str:
    raw = f"{student_id}|{company_name.strip().lower()}|{job_role.strip().lower()}|{drive_id.strip().lower()}|{offer_date.strip().lower()}"
    return "off_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def derive_student_placement_status(
    db: Session,
    student: Student,
    *,
    dataset_complete_for_placement: bool = True,
) -> Dict[str, Any]:
    """Derive placement status deterministically from PlacementOffer records and flag mismatches."""
    offers = (
        db.query(PlacementOffer)
        .filter(PlacementOffer.student_id == student.id)
        .order_by(PlacementOffer.id.asc())
        .all()
    )
    if not offers:
        if student.placement_status in ("placed", "offer_received", "offer_accepted", "multiple_active_offers"):
            record_conflict(
                db,
                student_id=student.id,
                register_number=student.register_number,
                conflict_type="placement_status_mismatch",
                field_name="placement_status",
                existing_value=student.placement_status,
                incoming_value="no_offer_records",
                existing_source="student_profile",
                incoming_source="placement_offers",
            )
            student.conflict_status = "has_conflicts"
            return {
                "derived_status": "requires_verification",
                "offers_count": 0,
                "active_offers_count": 0,
                "highest_active_lpa": None,
            }
        if not dataset_complete_for_placement and student.placement_status in ("", "unknown"):
            return {
                "derived_status": "placement_status_unknown",
                "offers_count": 0,
                "active_offers_count": 0,
                "highest_active_lpa": None,
            }
        return {
            "derived_status": student.placement_status or "unplaced",
            "offers_count": 0,
            "active_offers_count": 0,
            "highest_active_lpa": None,
        }

    accepted = [o for o in offers if o.offer_status == "accepted"]
    received = [o for o in offers if o.offer_status == "received"]
    active = accepted + received

    if len(active) > 1:
        derived = "multiple_active_offers"
    elif accepted:
        derived = "offer_accepted"
    elif received:
        derived = "offer_received"
    else:
        # Only inactive offers remain
        last_status = offers[-1].offer_status
        derived = f"offer_{last_status}" if last_status in INACTIVE_OFFER_STATUSES else "unplaced"

    # Flag if student was manually marked unplaced while holding an active offer
    if active and student.placement_status == "unplaced" and student.placed_company == "":
        # Sync if newly added offer, unless an explicit conflicting manual flag exists
        pass
    if not active and student.placement_status == "placed":
        record_conflict(
            db,
            student_id=student.id,
            register_number=student.register_number,
            conflict_type="placement_status_mismatch",
            field_name="placement_status",
            existing_value=student.placement_status,
            incoming_value=derived,
            existing_source="student_profile",
            incoming_source="placement_offers",
        )
        student.conflict_status = "has_conflicts"

    student.placement_status = derived
    if active:
        student.placed_company = ", ".join(dict.fromkeys(o.company_name for o in active))
    else:
        student.placed_company = ""

    lpas = [
        normalize_offer_ctc_lpa(o.total_annual_ctc, o.compensation_period, o.currency)
        for o in active
        if o.offer_type != "internship"
    ]
    valid_lpas = [x for x in lpas if x is not None]
    return {
        "derived_status": derived,
        "offers_count": len(offers),
        "active_offers_count": len(active),
        "highest_active_lpa": max(valid_lpas) if valid_lpas else None,
    }


def upsert_student_offer(
    db: Session,
    student: Student,
    *,
    company_name: str,
    job_role: str = "",
    drive_id: str = "",
    offer_date: str = "",
    offer_type: str = "full_time",
    total_annual_ctc: Optional[float] = None,
    fixed_compensation: Optional[float] = None,
    variable_compensation: Optional[float] = None,
    internship_stipend: Optional[float] = None,
    currency: str = "INR",
    compensation_period: str = "annual_lpa",
    offer_status: str = "received",
    source_ref: str = "manual",
    offer_uid: Optional[str] = None,
    actor: str = "faculty",
) -> Tuple[PlacementOffer, bool]:
    """Idempotently create or update an offer without duplicating offers on repeated ingestion."""
    uid = offer_uid or compute_offer_uid(student.id, company_name, job_role, drive_id, offer_date)
    existing = db.query(PlacementOffer).filter(PlacementOffer.offer_uid == uid).first()
    if existing:
        return existing, False

    offer = PlacementOffer(
        offer_uid=uid,
        student_id=student.id,
        company_name=company_name.strip(),
        job_role=job_role.strip(),
        drive_id=drive_id.strip(),
        offer_date=offer_date.strip(),
        offer_type=offer_type,
        total_annual_ctc=total_annual_ctc,
        fixed_compensation=fixed_compensation,
        variable_compensation=variable_compensation,
        internship_stipend=internship_stipend,
        currency=currency.upper(),
        compensation_period=compensation_period,
        offer_status=offer_status,
        source_ref=source_ref,
    )
    db.add(offer)
    db.flush()
    derive_student_placement_status(db, student)
    record_audit(db, actor, "offer_recorded", "placement_offer", offer.id, {"student_id": student.id, "company": company_name})
    db.commit()
    db.refresh(offer)
    return offer, True


def update_offer_status(
    db: Session,
    offer: PlacementOffer,
    new_status: str,
    actor: str = "faculty",
) -> PlacementOffer:
    """Update offer status (received/accepted/declined/withdrawn/revoked) and re-derive student status."""
    allowed = ACTIVE_OFFER_STATUSES | INACTIVE_OFFER_STATUSES
    if new_status not in allowed:
        raise ValueError(f"Invalid offer status '{new_status}'. Allowed: {sorted(allowed)}")
    offer.offer_status = new_status
    offer.updated_at = datetime.now(timezone.utc)
    student = db.query(Student).filter(Student.id == offer.student_id).first()
    if student:
        derive_student_placement_status(db, student)
    record_audit(db, actor, "offer_status_updated", "placement_offer", offer.id, {"status": new_status})
    db.commit()
    db.refresh(offer)
    return offer


def evaluate_student_placement_eligibility(
    db: Session,
    student: Student,
    *,
    policy: Optional[PlacementPolicy] = None,
    company_placed_allowed: Optional[bool] = None,
    company_upgrade_allowed: Optional[bool] = None,
    incoming_min_lpa: Optional[float] = None,
    incoming_max_lpa: Optional[float] = None,
    incoming_currency: str = "INR",
    incoming_opportunity_type: str = "full_time",
    unplaced_only_requested: bool = False,
    upgrade_only_requested: bool = False,
) -> Dict[str, Any]:
    """Deterministically evaluate offer limits, company restrictions, and package upgrade eligibility."""
    offers = (
        db.query(PlacementOffer)
        .filter(PlacementOffer.student_id == student.id)
        .order_by(PlacementOffer.id.asc())
        .all()
    )

    # Determine which offer statuses count under policy
    if policy and policy.counted_offer_statuses:
        counted_statuses = set(policy.counted_offer_statuses)
    else:
        counted_statuses = set(ACTIVE_OFFER_STATUSES)
    if policy and policy.count_withdrawn_declined_revoked:
        counted_statuses |= INACTIVE_OFFER_STATUSES

    separate_intern = policy.separate_internship_and_fulltime if policy else True
    comparable_offers = [
        o for o in offers
        if o.offer_status in counted_statuses
        and (not separate_intern or incoming_opportunity_type == "internship" or o.offer_type != "internship")
    ]
    if incoming_opportunity_type == "internship" and separate_intern:
        comparable_offers = [o for o in offers if o.offer_status in counted_statuses and o.offer_type == "internship"]

    active_offers = [o for o in offers if o.offer_status in ACTIVE_OFFER_STATUSES]
    existing_companies = list(dict.fromkeys(o.company_name for o in active_offers))

    # Reference CTC (highest_active by default, or most_recent if configured)
    comp_lpas: List[float] = []
    for o in comparable_offers:
        if o.offer_status not in ACTIVE_OFFER_STATUSES:
            continue
        lpa = normalize_offer_ctc_lpa(o.total_annual_ctc, o.compensation_period, o.currency)
        if lpa is not None:
            comp_lpas.append(lpa)

    ref_mode = policy.comparison_reference if policy else "highest_active"
    ref_lpa: Optional[float] = None
    if comp_lpas:
        ref_lpa = comp_lpas[-1] if ref_mode == "most_recent" else max(comp_lpas)

    max_offers = policy.max_offers_per_student if policy else None
    remaining_cap = (max(0, max_offers - len(comparable_offers)) if max_offers is not None else None)

    is_currently_placed = bool(active_offers) or student.placement_status in ("placed", "offer_received", "offer_accepted", "multiple_active_offers")

    base_info = {
        "placement_status": student.placement_status,
        "existing_companies": existing_companies,
        "existing_packages_lpa": comp_lpas,
        "highest_active_lpa": ref_lpa,
        "active_offer_count": len(active_offers),
        "counted_offer_count": len(comparable_offers),
        "remaining_offer_capacity": remaining_cap,
        "incoming_lpa": incoming_min_lpa,
        "package_improvement_lpa": (
            round(incoming_min_lpa - ref_lpa, 2)
            if (incoming_min_lpa is not None and ref_lpa is not None)
            else None
        ),
    }

    # Case 1: Student is unplaced
    if not is_currently_placed:
        if upgrade_only_requested:
            return {**base_info, "eligible": False, "category": "Excluded (unplaced, upgrade-only requested)", "explanation": "Student has no active offer for upgrade comparison."}
        return {**base_info, "eligible": True, "category": "Eligible unplaced student", "explanation": "Student has no active placement offers."}

    # Case 2: Student is placed, but request/company strictly requires unplaced only
    if unplaced_only_requested or company_placed_allowed is False:
        return {
            **base_info,
            "eligible": False,
            "category": "Excluded by placement restriction",
            "explanation": "Company or request restricts participation to unplaced students.",
        }

    # Case 3: Institutional policy blocks placed students unless upgrade is allowed
    if policy and policy.allow_placed_students is False and not policy.allow_package_upgrade:
        return {
            **base_info,
            "eligible": False,
            "category": "Excluded by institutional policy",
            "explanation": f"Policy '{policy.name}' does not allow already placed students.",
        }

    # Case 4: Offer limit reached
    if max_offers is not None and len(comparable_offers) >= max_offers:
        return {
            **base_info,
            "eligible": False,
            "category": "Reached permitted offer limit",
            "explanation": f"Student holds {len(comparable_offers)}/{max_offers} permitted offers.",
        }

    # Case 5: Package upgrade evaluation
    needs_upgrade_check = bool(
        (policy and policy.allow_package_upgrade)
        or company_upgrade_allowed
        or upgrade_only_requested
        or (incoming_min_lpa is not None)
    )
    if needs_upgrade_check:
        if (incoming_currency or "INR").upper() != "INR":
            return {
                **base_info,
                "eligible": False,
                "requires_verification": True,
                "category": "Requires verification (incompatible currency)",
                "explanation": f"Incoming currency '{incoming_currency}' cannot be compared without conversion policy.",
            }
        if incoming_opportunity_type == "internship" and separate_intern:
            return {
                **base_info,
                "eligible": False,
                "requires_verification": True,
                "category": "Requires verification (internship vs full-time)",
                "explanation": "Internship stipend is not directly comparable against full-time annual CTC.",
            }
        if incoming_min_lpa is None or ref_lpa is None:
            return {
                **base_info,
                "eligible": False,
                "requires_verification": True,
                "category": "Requires verification (missing compensation)",
                "explanation": "Existing or incoming compensation is missing for upgrade evaluation.",
            }

        strict_higher = policy.require_strictly_higher_package if (policy and policy.require_strictly_higher_package is not None) else True
        min_abs = (policy.min_absolute_upgrade_lpa or 0.0) if policy else 0.0
        min_pct = (policy.min_percentage_upgrade or 0.0) if policy else 0.0

        def _passes(cand_lpa: float) -> Tuple[bool, str]:
            diff = cand_lpa - ref_lpa
            if strict_higher and diff <= 0:
                return False, f"Incoming {cand_lpa} LPA is not strictly higher than active {ref_lpa} LPA."
            if not strict_higher and diff < 0:
                return False, f"Incoming {cand_lpa} LPA is lower than active {ref_lpa} LPA."
            if min_abs > 0 and diff < min_abs:
                return False, f"Improvement {diff:.2f} LPA is below required +{min_abs:.2f} LPA."
            if min_pct > 0 and ref_lpa > 0 and (diff / ref_lpa) * 100.0 < min_pct:
                return False, f"Improvement {(diff / ref_lpa) * 100:.1f}% is below required +{min_pct:.1f}%."
            return True, f"Qualifies for package upgrade (+{diff:.2f} LPA over {ref_lpa} LPA)."

        ok_min, msg_min = _passes(incoming_min_lpa)
        if incoming_max_lpa is not None and incoming_max_lpa != incoming_min_lpa:
            ok_max, _ = _passes(incoming_max_lpa)
            if not ok_max:
                return {**base_info, "eligible": False, "category": "Insufficient package for upgrade", "explanation": msg_min}
            if not ok_min and ok_max:
                return {
                    **base_info,
                    "eligible": False,
                    "requires_verification": True,
                    "category": "Requires verification (range overlap)",
                    "explanation": f"Range {incoming_min_lpa}–{incoming_max_lpa} LPA overlaps active {ref_lpa} LPA; depends on final offer.",
                }

        if not ok_min:
            return {**base_info, "eligible": False, "category": "Insufficient package for upgrade", "explanation": msg_min}
        return {**base_info, "eligible": True, "category": "Eligible package-upgrade candidate", "explanation": msg_min}

    return {
        **base_info,
        "eligible": True,
        "category": "Eligible placed student",
        "explanation": "Placed students permitted under current criteria.",
    }
