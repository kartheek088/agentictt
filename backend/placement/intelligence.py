"""Resume, project, GitHub, LinkedIn, and company JD intelligence."""

from __future__ import annotations

import base64
import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
from docx import Document as DocxDocument
from pypdf import PdfReader
from sqlalchemy.orm import Session

from backend.config import settings
from backend.placement.models import CompanyRequirement, Student, StudentDocument
from backend.placement.deduplication import (
    SKILL_ALIASES,
    check_document_duplicate,
    compute_content_hash,
    deduplicate_projects,
    deduplicate_skills,
    normalize_skill_name,
    record_conflict,
)
from backend.placement.offers import extract_compensation_from_text
from backend.placement.security import (
    record_audit,
    sanitize_untrusted_text,
    validate_external_url,
    validate_upload,
)

# Categorized canonical technologies for deterministic evidence extraction
PROGRAMMING_LANGUAGES = {
    "Python", "Java", "JavaScript", "TypeScript", "C", "C++", "C#", "Go", "Rust", "SQL",
}
FRAMEWORKS = {
    "React", "Next.js", "Node.js", "Express.js", "FastAPI", "Django", "Flask",
    "Spring Boot", "Spring", "Tailwind CSS", "PyTorch", "TensorFlow", "scikit-learn",
    "LangChain", "Pandas", "NumPy",
}
TOOLS_TECH = {
    "Docker", "Kubernetes", "Git", "GitHub", "Linux", "AWS", "GCP", "Azure",
    "MySQL", "PostgreSQL", "MongoDB", "SQLite", "Power BI", "Tableau",
    "Wireshark", "Nmap", "Burp Suite", "OWASP",
}

SEMANTIC_EVIDENCE_RULES: List[Tuple[str, List[str], str]] = [
    ("Python Backend", ["fastapi", "django", "flask", "uvicorn", "sqlalchemy"], "project_supported"),
    ("Java Backend", ["spring boot", "springboot", "spring mvc", "hibernate", "jpa"], "project_supported"),
    ("Frontend Web", ["react", "next.js", "nextjs", "tailwind", "vue", "angular", "vite"], "project_supported"),
    ("Node.js Backend", ["express", "express.js", "node.js", "nestjs"], "project_supported"),
    ("Applied Machine Learning", ["trained", "model training", "scikit-learn", "pytorch", "tensorflow", "random forest", "xgboost", "classification model"], "project_supported"),
    ("AI API Integration", ["openai api", "gemini api", "llm api", "openrouter", "langchain", "prompt engineering"], "project_supported"),
    ("Cybersecurity & PenTesting", ["wireshark", "nmap", "burp suite", "owasp", "penetration testing", "vulnerability", "siem", "ctf"], "project_supported"),
    ("Database Engineering", ["postgresql", "mysql", "mongodb", "sqlite", "schema design", "indexing", "query optimization"], "project_supported"),
]


def _get_doc_storage_dir() -> Path:
    custom_dir = (settings.PLACEMENT_DOCUMENT_STORAGE_PATH or "").strip()
    if custom_dir:
        target = Path(custom_dir)
    else:
        vol = (settings.RAILWAY_VOLUME_MOUNT_PATH or "").strip()
        base = Path(vol) if vol else (Path(__file__).resolve().parent.parent / "uploads")
        target = base / "placement_docs"
    target.mkdir(parents=True, exist_ok=True)
    return target


def extract_text_from_bytes(filename: str, content: bytes) -> Tuple[str, Optional[str]]:
    """Extract plain text from PDF, DOCX, or TXT/MD bytes. Returns (text, error)."""
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    try:
        if ext in (".txt", ".md"):
            return content.decode("utf-8", errors="replace"), None
        if ext == ".pdf":
            reader = PdfReader(io.BytesIO(content))
            pages = [(p.extract_text() or "") for p in reader.pages]
            text = "\n".join(pages).strip()
            if not text:
                return "", "PDF contains no extractable text (may be scanned/image-only)."
            return text, None
        if ext == ".docx":
            doc = DocxDocument(io.BytesIO(content))
            parts = [p.text for p in doc.paragraphs if p.text.strip()]
            for table in doc.tables:
                for row in table.rows:
                    parts.append(" | ".join(c.text.strip() for c in row.cells if c.text.strip()))
            text = "\n".join(parts).strip()
            if not text:
                return "", "DOCX document contains no extractable text."
            return text, None
        return "", f"Unsupported document format: {ext}"
    except Exception as exc:
        return "", f"Failed to parse document '{filename}': {exc}"


def _find_matching_skills_in_text(text: str) -> List[str]:
    low = text.lower()
    found: List[str] = []
    for alias, canonical in SKILL_ALIASES.items():
        if len(alias) <= 2:
            pat = r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])"
        elif alias == "c++":
            pat = r"(?<![a-z0-9])c\+\+(?![a-z0-9])"
        elif alias == "c#":
            pat = r"(?<![a-z0-9])c#(?![a-z0-9])"
        else:
            pat = r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])"
        if re.search(pat, low):
            found.append(canonical)
    return deduplicate_skills(found)


def _split_sections(text: str) -> Dict[str, List[str]]:
    """Split resume text into rough sections by common headings."""
    section_map: Dict[str, List[str]] = {"general": []}
    current = "general"
    headings = {
        "skills": ("skills", "technical skills", "technologies", "core competencies"),
        "projects": ("projects", "academic projects", "key projects", "personal projects"),
        "internships": ("experience", "internship", "internships", "work experience"),
        "certifications": ("certifications", "certificates", "courses", "licenses"),
        "achievements": ("achievements", "awards", "honors", "accomplishments"),
        "education": ("education", "academic", "academics", "qualification"),
    }
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        low = re.sub(r"[:\-_]+$", "", line.lower()).strip()
        matched = False
        if len(low) <= 40:
            for sec_key, aliases in headings.items():
                if low in aliases:
                    current = sec_key
                    section_map.setdefault(current, [])
                    matched = True
                    break
        if not matched:
            section_map.setdefault(current, []).append(line)
    return section_map


def extract_structured_resume_info(raw_text: str, source_name: str = "resume") -> Dict[str, Any]:
    """Deterministically extract structured resume fields and evidence snippets without fabrication."""
    safe_text = sanitize_untrusted_text(raw_text)
    sections = _split_sections(safe_text)

    all_skills = _find_matching_skills_in_text(safe_text)
    languages = [s for s in all_skills if s in PROGRAMMING_LANGUAGES]
    frameworks = [s for s in all_skills if s in FRAMEWORKS]
    tools = [s for s in all_skills if s in TOOLS_TECH]

    # Projects extraction from project section lines
    proj_lines = sections.get("projects", [])
    projects: List[Dict[str, Any]] = []
    for line in proj_lines:
        clean = line.lstrip("•-* ").strip()
        if len(clean) < 8:
            continue
        if ":" in clean or " - " in clean or " | " in clean:
            title = re.split(r"[:\-|]", clean, maxsplit=1)[0].strip()
            desc = clean
        else:
            title = clean[:70]
            desc = clean
        proj_skills = _find_matching_skills_in_text(clean)
        inferred_domains = []
        c_low = clean.lower()
        for domain_label, triggers, _ in SEMANTIC_EVIDENCE_RULES:
            if any(t in c_low for t in triggers):
                inferred_domains.append(domain_label)
        projects.append({
            "title": title,
            "description": desc,
            "skills": proj_skills,
            "inferred_domains": inferred_domains,
            "source": source_name,
        })
    projects = deduplicate_projects(projects)

    # Internships
    internships: List[Dict[str, Any]] = []
    for line in sections.get("internships", []):
        clean = line.lstrip("•-* ").strip()
        if len(clean) >= 8:
            internships.append({
                "summary": clean,
                "skills": _find_matching_skills_in_text(clean),
                "source": source_name,
            })

    # Certifications & Achievements
    certifications = [l.lstrip("•-* ").strip() for l in sections.get("certifications", []) if len(l.strip()) >= 4]
    achievements = [l.lstrip("•-* ").strip() for l in sections.get("achievements", []) if len(l.strip()) >= 4]

    # Evidence snippets distinguishing self_reported vs project_supported vs internship_supported
    evidence_snippets: List[Dict[str, str]] = []
    for p in projects:
        for sk in p.get("skills", []):
            evidence_snippets.append({
                "skill": sk,
                "evidence_type": "project_supported",
                "excerpt": p["description"][:180],
                "source": source_name,
            })
        for dom in p.get("inferred_domains", []):
            evidence_snippets.append({
                "skill": dom,
                "evidence_type": "project_supported",
                "excerpt": p["description"][:180],
                "source": source_name,
            })
    for intern in internships:
        for sk in intern.get("skills", []):
            evidence_snippets.append({
                "skill": sk,
                "evidence_type": "internship_supported",
                "excerpt": intern["summary"][:180],
                "source": source_name,
            })
    supported_keys = {e["skill"].lower() for e in evidence_snippets}
    for sk in all_skills:
        if sk.lower() not in supported_keys:
            evidence_snippets.append({
                "skill": sk,
                "evidence_type": "self_reported",
                "excerpt": f"Mentioned in {source_name}",
                "source": source_name,
            })

    # Links
    gh_match = re.search(r"https?://(?:www\.)?github\.com/([A-Za-z0-9-]+)", safe_text, re.I)
    li_match = re.search(r"https?://(?:www\.)?linkedin\.com/in/[A-Za-z0-9\-_%]+/?", safe_text, re.I)

    # Academic hints (never overwrite official DB values; flagged as conflict if different)
    cgpa_match = re.search(r"(?i)\bcgpa\s*[:\-]?\s*(\d(?:\.\d{1,2})?)\b", safe_text)
    pct_match = re.search(r"(?i)\b(?:percentage|aggregate)\s*[:\-]?\s*(\d{2}(?:\.\d{1,2})?)\s*%?", safe_text)

    return {
        "technical_skills": all_skills,
        "programming_languages": languages,
        "frameworks": frameworks,
        "tools_technologies": tools,
        "projects": projects,
        "internships": internships,
        "certifications": certifications,
        "achievements": achievements,
        "evidence_snippets": evidence_snippets,
        "github_username": gh_match.group(1) if gh_match else "",
        "linkedin_url": li_match.group(0) if li_match else "",
        "extracted_cgpa": float(cgpa_match.group(1)) if cgpa_match else None,
        "extracted_percentage": float(pct_match.group(1)) if pct_match else None,
    }


def ingest_student_document(
    db: Session,
    student: Student,
    filename: str,
    content: bytes,
    doc_type: str = "resume",
    actor: str = "faculty",
) -> Dict[str, Any]:
    """Store, deduplicate, version, and parse a student's resume or project document."""
    err = validate_upload(filename, content)
    if err:
        raise ValueError(err)

    content_hash = compute_content_hash(content)
    identical, next_ver = check_document_duplicate(db, student.id, doc_type, content_hash)
    if identical is not None:
        return {
            "duplicate": True,
            "message": f"Identical {doc_type} already exists (v{identical.version}, hash {content_hash[:10]}).",
            "document_id": identical.id,
            "version": identical.version,
            "parse_status": identical.parse_status,
        }

    # Mark previous versions as not latest
    db.query(StudentDocument).filter(
        StudentDocument.student_id == student.id,
        StudentDocument.doc_type == doc_type,
        StudentDocument.is_latest == True,
    ).update({"is_latest": False})

    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "txt"
    storage_dir = _get_doc_storage_dir()
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", filename)
    dest = storage_dir / f"student_{student.id}_v{next_ver}_{content_hash[:8]}_{safe_name}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(content)

    raw_text, parse_err = extract_text_from_bytes(filename, content)
    if parse_err:
        doc = StudentDocument(
            student_id=student.id,
            doc_type=doc_type,
            filename=filename,
            file_type=ext,
            content_hash=content_hash,
            version=next_ver,
            is_latest=True,
            storage_path=str(dest),
            raw_text="",
            extracted_data={},
            evidence_snippets=[],
            parse_status="failed",
            parse_error=parse_err,
            source_ref=f"{doc_type}:{filename}:v{next_ver}",
        )
        db.add(doc)
        record_audit(db, actor, "document_upload_failed", "student", student.id, {"filename": filename, "error": parse_err})
        db.commit()
        return {
            "duplicate": False,
            "document_id": doc.id,
            "version": next_ver,
            "parse_status": "failed",
            "parse_error": parse_err,
        }

    extracted = extract_structured_resume_info(raw_text, source_name=f"{doc_type}:{filename}:v{next_ver}")
    doc = StudentDocument(
        student_id=student.id,
        doc_type=doc_type,
        filename=filename,
        file_type=ext,
        content_hash=content_hash,
        version=next_ver,
        is_latest=True,
        storage_path=str(dest),
        raw_text=sanitize_untrusted_text(raw_text),
        extracted_data=extracted,
        evidence_snippets=extracted.get("evidence_snippets", []),
        parse_status="parsed",
        parse_error="",
        source_ref=f"{doc_type}:{filename}:v{next_ver}",
    )
    db.add(doc)

    # Merge technical evidence into canonical Student (without overwriting official academic marks!)
    student.technical_skills = deduplicate_skills(list(student.technical_skills or []) + extracted["technical_skills"])
    student.programming_languages = deduplicate_skills(list(student.programming_languages or []) + extracted["programming_languages"])
    student.frameworks = deduplicate_skills(list(student.frameworks or []) + extracted["frameworks"])
    student.tools_technologies = deduplicate_skills(list(student.tools_technologies or []) + extracted["tools_technologies"])
    student.projects = deduplicate_projects(list(student.projects or []) + extracted["projects"])
    student.internships = list(student.internships or []) + extracted["internships"]
    student.certifications = list(dict.fromkeys(list(student.certifications or []) + extracted["certifications"]))
    student.achievements = list(dict.fromkeys(list(student.achievements or []) + extracted["achievements"]))

    if extracted.get("github_username") and not student.github_username:
        student.github_username = extracted["github_username"]
    if extracted.get("linkedin_url") and not student.linkedin_url:
        student.linkedin_url = extracted["linkedin_url"]

    # Official academic records take precedence; flag self-reported resume mismatch instead of overwriting
    if extracted.get("extracted_cgpa") is not None and student.cgpa is not None:
        if abs(student.cgpa - extracted["extracted_cgpa"]) > 0.05:
            record_conflict(
                db,
                student_id=student.id,
                register_number=student.register_number,
                conflict_type="academic_mismatch",
                field_name="cgpa",
                existing_value=student.cgpa,
                incoming_value=extracted["extracted_cgpa"],
                existing_source=str((student.source_metadata or {}).get("academic_source", "official_record")),
                incoming_source=doc.source_ref,
            )
            student.conflict_status = "has_conflicts"

    meta = dict(student.source_metadata or {})
    meta["latest_resume"] = doc.source_ref
    student.source_metadata = meta
    student.updated_at = datetime.now(timezone.utc)

    record_audit(db, actor, "document_uploaded", "student", student.id, {"filename": filename, "version": next_ver})
    db.commit()
    return {
        "duplicate": False,
        "document_id": doc.id,
        "version": next_ver,
        "parse_status": "parsed",
        "extracted_skills_count": len(extracted["technical_skills"]),
        "extracted_projects_count": len(extracted["projects"]),
    }


def fetch_github_profile_evidence(
    db: Session,
    student: Student,
    github_username_or_url: Optional[str] = None,
    actor: str = "faculty",
) -> Dict[str, Any]:
    """Fetch public GitHub repo metadata via permitted GitHub REST API with SSRF protection."""
    raw = (github_username_or_url or student.github_username or "").strip()
    if not raw:
        return {"success": False, "error": "No GitHub username or URL associated with this student."}

    m = re.search(r"github\.com/([A-Za-z0-9-]+)", raw)
    username = m.group(1) if m else raw.lstrip("@").split("/")[0]
    if not re.match(r"^[A-Za-z0-9-]+$", username):
        return {"success": False, "error": f"Invalid GitHub username format: {username}"}

    api_url = f"https://api.github.com/users/{username}/repos?per_page=15&sort=updated"
    ok, reason = validate_external_url(api_url, allowed_hosts={"api.github.com"})
    if not ok:
        return {"success": False, "error": f"Blocked external URL: {reason}"}

    try:
        with httpx.Client(timeout=8.0, follow_redirects=False) as client:
            resp = client.get(api_url, headers={"Accept": "application/vnd.github+json", "User-Agent": "Chronos-Placement-Agent"})
            if resp.status_code == 404:
                return {"success": False, "error": f"GitHub user '{username}' not found."}
            if resp.status_code == 403:
                return {"success": False, "error": "GitHub API rate limit exceeded. Try again later."}
            if resp.status_code >= 400:
                return {"success": False, "error": f"GitHub API returned HTTP {resp.status_code}."}
            repos = resp.json()
    except Exception as exc:
        return {"success": False, "error": f"GitHub retrieval unavailable: {exc}"}

    analyzed_repos: List[Dict[str, Any]] = []
    discovered_langs: List[str] = []
    discovered_skills: List[str] = []
    non_fork_repos = [r for r in repos[:12] if isinstance(r, dict) and not r.get("fork")]

    for idx, repo in enumerate(non_fork_repos):
        repo_name = str(repo.get("name") or "")
        desc = sanitize_untrusted_text(str(repo.get("description") or ""), max_chars=400)
        lang = str(repo.get("language") or "").strip()
        if lang:
            discovered_langs.append(normalize_skill_name(lang))
        topics = [normalize_skill_name(str(t)) for t in (repo.get("topics") or []) if t]

        # Selectively inspect README for top 3 non-fork repos to ground implementation evidence
        readme_excerpt = ""
        readme_skills: List[str] = []
        if idx < 3 and repo_name:
            readme_url = f"https://api.github.com/repos/{username}/{repo_name}/readme"
            r_ok, _ = validate_external_url(readme_url, allowed_hosts={"api.github.com"})
            if r_ok:
                try:
                    with httpx.Client(timeout=5.0, follow_redirects=False) as rclient:
                        r_resp = rclient.get(
                            readme_url,
                            headers={"Accept": "application/vnd.github.raw+json", "User-Agent": "Chronos-Placement-Agent"},
                        )
                        if r_resp.status_code == 200 and r_resp.text:
                            clean_readme = sanitize_untrusted_text(r_resp.text, max_chars=3000)
                            readme_excerpt = clean_readme[:280]
                            readme_skills = _find_matching_skills_in_text(clean_readme)
                            discovered_skills.extend(readme_skills)
                except Exception:
                    pass

        text_blob = f"{repo_name} {desc} {' '.join(topics)} {readme_excerpt}".lower()
        inferred_domains = [
            dom for dom, triggers, _ in SEMANTIC_EVIDENCE_RULES if any(t in text_blob for t in triggers)
        ]
        analyzed_repos.append({
            "title": repo_name,
            "description": desc,
            "language": lang,
            "topics": topics,
            "skills": readme_skills,
            "readme_inspected": bool(readme_excerpt),
            "readme_excerpt": readme_excerpt,
            "inferred_domains": inferred_domains,
            "url": str(repo.get("html_url") or ""),
            "updated_at": str(repo.get("updated_at") or ""),
            "source": f"github:{username}",
        })

    student.github_username = username
    student.programming_languages = deduplicate_skills(list(student.programming_languages or []) + discovered_langs)
    student.technical_skills = deduplicate_skills(list(student.technical_skills or []) + discovered_skills)
    student.projects = deduplicate_projects(list(student.projects or []) + analyzed_repos)
    ext_data = dict(student.external_profile_data or {})
    ext_data["github"] = {
        "username": username,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "repo_count": len(analyzed_repos),
        "languages": deduplicate_skills(discovered_langs),
        "repos": analyzed_repos,
    }
    student.external_profile_data = ext_data
    student.updated_at = datetime.now(timezone.utc)
    record_audit(db, actor, "github_inspected", "student", student.id, {"username": username, "repos": len(analyzed_repos)})
    db.commit()

    return {
        "success": True,
        "username": username,
        "repos_analyzed": len(analyzed_repos),
        "languages": deduplicate_skills(discovered_langs),
        "repos": analyzed_repos,
    }


def attach_linkedin_evidence(
    db: Session,
    student: Student,
    linkedin_url: str = "",
    profile_text: str = "",
    actor: str = "faculty",
) -> Dict[str, Any]:
    """Associate authorized LinkedIn URL or student/faculty-submitted profile text (never scrapes)."""
    if linkedin_url:
        ok, reason = validate_external_url(linkedin_url, allowed_hosts={"linkedin.com", "www.linkedin.com"})
        if not ok:
            return {"success": False, "error": f"Invalid LinkedIn URL: {reason}"}
        student.linkedin_url = linkedin_url.strip()

    extracted: Dict[str, Any] = {}
    if profile_text.strip():
        extracted = extract_structured_resume_info(profile_text, source_name="linkedin_submitted")
        student.technical_skills = deduplicate_skills(list(student.technical_skills or []) + extracted["technical_skills"])
        student.internships = list(student.internships or []) + extracted["internships"]
        student.certifications = list(dict.fromkeys(list(student.certifications or []) + extracted["certifications"]))

    ext_data = dict(student.external_profile_data or {})
    ext_data["linkedin"] = {
        "url": student.linkedin_url,
        "submitted_at": datetime.now(timezone.utc).isoformat(),
        "has_submitted_text": bool(profile_text.strip()),
        "note": "Authorized student/faculty-submitted LinkedIn data (live scraping disabled by policy).",
    }
    student.external_profile_data = ext_data
    student.updated_at = datetime.now(timezone.utc)
    record_audit(db, actor, "linkedin_attached", "student", student.id, {"has_text": bool(profile_text.strip())})
    db.commit()
    return {
        "success": True,
        "linkedin_url": student.linkedin_url,
        "extracted_skills": extracted.get("technical_skills", []),
        "note": "Stored authorized LinkedIn profile data. Live LinkedIn scraping is intentionally disabled.",
    }


def extract_text_from_image_bytes(filename: str, content: bytes) -> Tuple[str, Optional[str]]:
    """Extract visible recruitment text from a screenshot using configured vision LLM, or fail truthfully."""
    if not settings.is_ai_configured:
        return (
            "",
            f"Screenshot OCR for '{filename}' is unavailable without a configured AI vision key. Please paste the text version of the communication.",
        )

    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "png"
    mime = f"image/{'jpeg' if ext in ('jpg', 'jpeg') else ext}"
    b64 = base64.b64encode(content).decode("ascii")
    prompt = (
        "Transcribe all visible text in this recruitment communication screenshot accurately. "
        "Mark any unreadable or cut-off portions as [UNREADABLE]. Do not invent missing text."
    )
    try:
        if settings.active_llm_provider == "openrouter":
            from langchain_openai import ChatOpenAI
            from langchain_core.messages import HumanMessage

            llm = ChatOpenAI(
                model=settings.OPENROUTER_MODEL,
                api_key=settings.OPENROUTER_API_KEY,
                base_url=settings.OPENROUTER_BASE_URL,
                temperature=0.0,
                max_tokens=1500,
                timeout=30,
            )
        else:
            from langchain_google_genai import ChatGoogleGenerativeAI
            from langchain_core.messages import HumanMessage

            llm = ChatGoogleGenerativeAI(
                model=settings.GEMINI_MODEL,
                google_api_key=settings.GOOGLE_API_KEY,
                temperature=0.0,
                timeout=30,
            )

        msg = HumanMessage(
            content=[
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
            ]
        )
        resp = llm.invoke([msg])
        text = resp.content if isinstance(resp.content, str) else str(resp.content)
        if not text.strip():
            return "", f"Could not extract readable text from '{filename}'. Please paste the text version."
        return text.strip(), None
    except Exception as exc:
        return "", f"Screenshot OCR failed for '{filename}': {exc}. Please paste the text version."


def _extract_single_doc_signals(safe_text: str) -> Dict[str, Any]:
    """Extract academic, skill, placement restriction, compensation, and admin signals from one text."""
    low = safe_text.lower()
    comp_m = re.search(r"(?im)^(?:company|organization|hiring\s*for)\s*[:\-]\s*(.+)$", safe_text)
    role_m = re.search(r"(?im)^(?:role|position|job\s*title|profile)\s*[:\-]\s*(.+)$", safe_text)

    min_cgpa: Optional[float] = None
    cgpa_m = re.search(r"(?i)(?:cgpa|gpa)\s*(?:>=|>|of|above|min(?:imum)?\s*[:\-]?)\s*(\d(?:\.\d{1,2})?)", safe_text)
    if cgpa_m:
        min_cgpa = float(cgpa_m.group(1))

    min_pct: Optional[float] = None
    pct_m = re.search(r"(?i)(?:percentage|aggregate|marks)\s*(?:>=|>|of|above|min(?:imum)?\s*[:\-]?)\s*(\d{2}(?:\.\d{1,2})?)\s*%?", safe_text)
    if pct_m:
        min_pct = float(pct_m.group(1))

    max_arrears: Optional[int] = None
    if re.search(r"(?i)\b(?:no|zero|0)\s+(?:standing|current|active)?\s*arrears\b|\bno\s+backlogs\b", safe_text):
        max_arrears = 0
    else:
        arr_m = re.search(r"(?i)(?:max(?:imum)?\s*(?:standing\s*)?arrears|arrears\s*(?:<=|up\s*to))\s*[:\-]?\s*(\d+)", safe_text)
        if arr_m:
            max_arrears = int(arr_m.group(1))

    allow_history: Optional[bool] = None
    if re.search(r"(?i)no\s+history\s+of\s+arrears", safe_text):
        allow_history = False

    batch_m = re.search(r"\b(202[4-9](?:-202[6-9])?)\b", safe_text)
    batch = batch_m.group(1) if batch_m else ""

    # Placed students & upgrade restrictions
    placed_allowed: Optional[bool] = None
    if re.search(r"(?i)\b(?:only\s+unplaced|unplaced\s+(?:students\s+)?only|not\s+(?:for|eligible\s+for)\s+(?:already\s+)?placed|exclude\s+placed)\b", safe_text):
        placed_allowed = False
    elif re.search(r"(?i)\b(?:placed\s+(?:students\s+)?(?:can|may|are\s+eligible|allowed)|dream\s+offer|package\s+upgrade|upgrade\s+allowed)\b", safe_text):
        placed_allowed = True

    upgrade_allowed: Optional[bool] = None
    if re.search(r"(?i)\b(?:upgrade\s+allowed|package\s+upgrade|dream\s+offer|higher\s+package)\b", safe_text):
        upgrade_allowed = True
    elif placed_allowed is False:
        upgrade_allowed = False

    # Separate administrative instructions / deadlines from eligibility criteria
    admin_notes: List[str] = []
    mandatory_skills: List[str] = []
    preferred_skills: List[str] = []
    eligibility_lines: List[str] = []

    for line in safe_text.splitlines():
        l_strip = line.strip()
        if not l_strip:
            continue
        l_low = l_strip.lower()
        if any(kw in l_low for kw in ("deadline", "last date", "apply before", "register by", "submit by", "google form", "forms.gle", "venue", "ppt ", "pre-placement talk", "reporting time")):
            admin_notes.append(l_strip)
            continue
        eligibility_lines.append(l_strip)
        line_skills = _find_matching_skills_in_text(l_strip)
        if not line_skills:
            continue
        if any(w in l_low for w in ("prefer", "nice to have", "bonus", "optional", "plus", "good to have")):
            preferred_skills.extend(line_skills)
        else:
            mandatory_skills.extend(line_skills)

    elig_blob = "\n".join(eligibility_lines)
    all_skills = _find_matching_skills_in_text(elig_blob)
    mandatory_skills = deduplicate_skills(mandatory_skills or all_skills)
    preferred_skills = [s for s in deduplicate_skills(preferred_skills) if s not in mandatory_skills]

    eligible_depts: List[str] = []
    for token in ("CSE", "CS", "IT", "ECE", "EEE", "AIDS", "AI&DS", "CYBER"):
        if re.search(r"\b" + re.escape(token) + r"\b", elig_blob, re.I):
            eligible_depts.append(token.upper())

    comp_info = extract_compensation_from_text(safe_text)
    return {
        "company_name": comp_m.group(1).strip()[:150] if comp_m else "",
        "role": role_m.group(1).strip()[:150] if role_m else "",
        "min_cgpa": min_cgpa,
        "min_percentage": min_pct,
        "max_standing_arrears": max_arrears,
        "allow_history_of_arrears": allow_history,
        "graduation_batch": batch,
        "placed_students_allowed": placed_allowed,
        "upgrade_allowed": upgrade_allowed,
        "mandatory_skills": mandatory_skills,
        "preferred_skills": preferred_skills,
        "eligible_departments": list(dict.fromkeys(eligible_depts)),
        "administrative_notes": admin_notes,
        "internship_requirements": "Required" if "internship required" in low else ("Preferred" if "internship" in low else ""),
        **comp_info,
    }


def parse_company_requirement(
    db: Session,
    raw_text: str,
    company_name: str = "",
    role: str = "",
    source_filename: str = "",
    communication_type: str = "jd",
    extra_documents: Optional[List[Tuple[str, str]]] = None,
    actor: str = "faculty",
) -> CompanyRequirement:
    """Extract structured company criteria from unstructured JD/WhatsApp/email/multi-doc inputs without inventing missing fields."""
    safe_primary = sanitize_untrusted_text(raw_text)
    docs: List[Tuple[str, str]] = [(source_filename or "primary", safe_primary)]
    for fname, txt in extra_documents or []:
        docs.append((fname, sanitize_untrusted_text(txt)))

    signals_list = [(fname, _extract_single_doc_signals(txt)) for fname, txt in docs]
    primary_sig = signals_list[0][1]

    # Detect conflicts across multiple documents
    conflicts: List[str] = []
    ambiguities: List[str] = list(primary_sig.get("ambiguities", []))

    def _merge_scalar(field: str):
        vals = [(fn, sig[field]) for fn, sig in signals_list if sig.get(field) is not None and sig.get(field) != ""]
        if not vals:
            return None
        distinct = {str(v) for _, v in vals}
        if len(distinct) > 1:
            detail = ", ".join(f"{fn}={v}" for fn, v in vals)
            conflicts.append(f"Conflicting '{field}' across documents: {detail}")
        return vals[0][1]

    comp = company_name.strip() or _merge_scalar("company_name") or "Unspecified Company"
    r_title = role.strip() or _merge_scalar("role") or "Unspecified Role"
    min_cgpa = _merge_scalar("min_cgpa")
    min_pct = _merge_scalar("min_percentage")
    max_arrears = _merge_scalar("max_standing_arrears")
    allow_history = _merge_scalar("allow_history_of_arrears")
    batch = _merge_scalar("graduation_batch") or ""
    placed_allowed = _merge_scalar("placed_students_allowed")
    upgrade_allowed = _merge_scalar("upgrade_allowed")
    opp_type = _merge_scalar("opportunity_type") or "unknown"
    comp_raw = _merge_scalar("compensation_raw") or ""
    comp_min = _merge_scalar("compensation_min_lpa")
    comp_max = _merge_scalar("compensation_max_lpa")
    comp_curr = _merge_scalar("compensation_currency") or "INR"
    comp_period = _merge_scalar("compensation_period") or "unknown"
    stipend = _merge_scalar("stipend_monthly")

    mandatory_skills = deduplicate_skills([s for _, sig in signals_list for s in sig["mandatory_skills"]])
    preferred_skills = [
        s for s in deduplicate_skills([s for _, sig in signals_list for s in sig["preferred_skills"]])
        if s not in mandatory_skills
    ]
    eligible_depts = list(dict.fromkeys(d for _, sig in signals_list for d in sig["eligible_departments"]))
    admin_notes = list(dict.fromkeys(n for _, sig in signals_list for n in sig["administrative_notes"]))

    if "[UNREADABLE]" in safe_primary:
        ambiguities.append("Source screenshot contained unreadable text marked [UNREADABLE].")

    combined_raw = "\n\n---\n\n".join(f"[{fn}]\n{txt}" for fn, txt in docs)

    req = CompanyRequirement(
        company_name=comp,
        role=r_title,
        source_filename=source_filename or (", ".join(fn for fn, _ in docs) if len(docs) > 1 else ""),
        communication_type="multi_doc" if len(docs) > 1 else communication_type,
        raw_text=combined_raw,
        eligible_departments=eligible_depts,
        graduation_batch=batch,
        min_cgpa=min_cgpa,
        min_percentage=min_pct,
        max_standing_arrears=max_arrears,
        allow_history_of_arrears=allow_history,
        mandatory_skills=mandatory_skills,
        preferred_skills=preferred_skills,
        project_requirements=[],
        internship_requirements=primary_sig.get("internship_requirements", ""),
        opportunity_type=opp_type,
        compensation_raw=comp_raw,
        compensation_min_lpa=comp_min,
        compensation_max_lpa=comp_max,
        compensation_currency=comp_curr,
        compensation_period=comp_period,
        stipend_monthly=stipend,
        placed_students_allowed=placed_allowed,
        upgrade_allowed=upgrade_allowed,
        administrative_notes=admin_notes,
        ambiguities=list(dict.fromkeys(ambiguities)),
        conflicts=conflicts,
        requested_output_fields=[],
        other_conditions={},
        extraction_notes="Extracted deterministically from recruitment communication. Administrative deadlines are separated from student eligibility.",
    )
    db.add(req)
    record_audit(db, actor, "company_jd_parsed", "company_requirement", comp, {"role": r_title, "type": req.communication_type})
    db.commit()
    db.refresh(req)
    return req
