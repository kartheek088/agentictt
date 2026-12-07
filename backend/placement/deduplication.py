"""Deduplication, canonical identity, skill normalization, and conflict detection."""

from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from backend.placement.models import Student, StudentConflict, StudentDocument

# Canonical skill aliases: maps lowercase alias -> canonical display name.
# Distinct technologies (e.g. Java vs JavaScript, C vs C++ vs C#) are kept strictly separate.
SKILL_ALIASES: Dict[str, str] = {
    "py": "Python",
    "python3": "Python",
    "python": "Python",
    "js": "JavaScript",
    "javascript": "JavaScript",
    "ecmascript": "JavaScript",
    "ts": "TypeScript",
    "typescript": "TypeScript",
    "java": "Java",
    "c": "C",
    "c++": "C++",
    "cpp": "C++",
    "c#": "C#",
    "csharp": "C#",
    "go": "Go",
    "golang": "Go",
    "rust": "Rust",
    "sql": "SQL",
    "mysql": "MySQL",
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "mongodb": "MongoDB",
    "mongo": "MongoDB",
    "sqlite": "SQLite",
    "reactjs": "React",
    "react.js": "React",
    "react": "React",
    "nextjs": "Next.js",
    "next.js": "Next.js",
    "nodejs": "Node.js",
    "node.js": "Node.js",
    "node": "Node.js",
    "expressjs": "Express.js",
    "express": "Express.js",
    "fastapi": "FastAPI",
    "django": "Django",
    "flask": "Flask",
    "springboot": "Spring Boot",
    "spring boot": "Spring Boot",
    "spring": "Spring",
    "tailwindcss": "Tailwind CSS",
    "tailwind": "Tailwind CSS",
    "html": "HTML",
    "html5": "HTML",
    "css": "CSS",
    "css3": "CSS",
    "docker": "Docker",
    "k8s": "Kubernetes",
    "kubernetes": "Kubernetes",
    "git": "Git",
    "github": "GitHub",
    "linux": "Linux",
    "aws": "AWS",
    "gcp": "GCP",
    "azure": "Azure",
    "ml": "Machine Learning",
    "machine learning": "Machine Learning",
    "dl": "Deep Learning",
    "deep learning": "Deep Learning",
    "nlp": "NLP",
    "pytorch": "PyTorch",
    "tensorflow": "TensorFlow",
    "tf": "TensorFlow",
    "scikit-learn": "scikit-learn",
    "sklearn": "scikit-learn",
    "pandas": "Pandas",
    "numpy": "NumPy",
    "langchain": "LangChain",
    "powerbi": "Power BI",
    "power bi": "Power BI",
    "tableau": "Tableau",
    "cybersecurity": "Cybersecurity",
    "network security": "Network Security",
    "wireshark": "Wireshark",
    "nmap": "Nmap",
    "burp suite": "Burp Suite",
    "burpsuite": "Burp Suite",
    "owasp": "OWASP",
}


def normalize_register_number(reg: str) -> str:
    """Normalize institutional register number for canonical identity matching."""
    return re.sub(r"\s+", "", (reg or "").strip().upper())


def normalize_skill_name(skill: str) -> str:
    """Normalize recognized skill aliases without merging distinct technologies."""
    raw = re.sub(r"\s+", " ", (skill or "").strip())
    if not raw:
        return ""
    key = raw.lower()
    return SKILL_ALIASES.get(key, raw)


def deduplicate_skills(skills: List[str]) -> List[str]:
    """Normalize and deduplicate a list of skills preserving first-seen order."""
    seen: set[str] = set()
    result: List[str] = []
    for s in skills:
        norm = normalize_skill_name(s)
        if not norm:
            continue
        k = norm.lower()
        if k not in seen:
            seen.add(k)
            result.append(norm)
    return result


def deduplicate_projects(projects: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Deduplicate project dicts by normalized title + source while keeping distinct projects."""
    seen: set[str] = set()
    out: List[Dict[str, Any]] = []
    for p in projects:
        if not isinstance(p, dict):
            continue
        title = re.sub(r"\s+", " ", str(p.get("title") or "").strip()).lower()
        url = str(p.get("url") or "").strip().lower()
        key = f"{title}|{url}" if title or url else ""
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


def compute_content_hash(data: bytes) -> str:
    """Return SHA-256 hex digest of raw document bytes."""
    return hashlib.sha256(data).hexdigest()


def compute_dataset_version_hash(db: Session) -> str:
    """Compute a deterministic hash of current student records to detect stale exports."""
    rows = (
        db.query(Student.id, Student.register_number, Student.updated_at, Student.cgpa, Student.academic_percentage, Student.standing_arrears, Student.placement_status)
        .order_by(Student.id)
        .all()
    )
    payload = "|".join(
        f"{r[0]}:{r[1]}:{r[2].isoformat() if r[2] else ''}:{r[3]}:{r[4]}:{r[5]}:{r[6]}"
        for r in rows
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def deduplicate_student_records(students: List[Student]) -> List[Student]:
    """Ensure unique canonical students by id and normalized register_number."""
    seen_ids: set[int] = set()
    seen_regs: set[str] = set()
    unique: List[Student] = []
    for s in students:
        reg = normalize_register_number(s.register_number)
        if s.id in seen_ids or (reg and reg in seen_regs):
            continue
        seen_ids.add(s.id)
        if reg:
            seen_regs.add(reg)
        unique.append(s)
    return unique


def record_conflict(
    db: Session,
    *,
    student_id: Optional[int],
    register_number: str,
    conflict_type: str,
    field_name: str,
    existing_value: Any,
    incoming_value: Any,
    existing_source: str,
    incoming_source: str,
) -> StudentConflict:
    """Create or reuse an open StudentConflict without silently overwriting data."""
    ex_str = str(existing_value if existing_value is not None else "")
    in_str = str(incoming_value if incoming_value is not None else "")
    existing = (
        db.query(StudentConflict)
        .filter(
            StudentConflict.student_id == student_id,
            StudentConflict.register_number == register_number,
            StudentConflict.conflict_type == conflict_type,
            StudentConflict.field_name == field_name,
            StudentConflict.incoming_value == in_str,
            StudentConflict.status == "open",
        )
        .first()
    )
    if existing:
        return existing
    conflict = StudentConflict(
        student_id=student_id,
        register_number=register_number,
        conflict_type=conflict_type,
        field_name=field_name,
        existing_value=ex_str,
        incoming_value=in_str,
        existing_source=existing_source,
        incoming_source=incoming_source,
        status="open",
    )
    db.add(conflict)
    return conflict


def check_document_duplicate(
    db: Session,
    student_id: int,
    doc_type: str,
    content_hash: str,
) -> Tuple[Optional[StudentDocument], int]:
    """Return (existing_identical_doc, next_version_number)."""
    identical = (
        db.query(StudentDocument)
        .filter(
            StudentDocument.student_id == student_id,
            StudentDocument.doc_type == doc_type,
            StudentDocument.content_hash == content_hash,
        )
        .first()
    )
    latest = (
        db.query(StudentDocument)
        .filter(
            StudentDocument.student_id == student_id,
            StudentDocument.doc_type == doc_type,
        )
        .order_by(StudentDocument.version.desc())
        .first()
    )
    next_ver = (latest.version + 1) if latest else 1
    return identical, next_ver
