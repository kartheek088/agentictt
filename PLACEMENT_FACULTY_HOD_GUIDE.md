# Chronos Academic — Faculty & HOD Guide: Placement Intelligence System

This guide explains how Faculty, Placement Coordinators, and HODs use the **Placement Agent** to manage student data, analyze resumes and company communications, apply placement policies, and export validated shortlists.

> **Important:** The Placement database (`placement.db`) is completely independent of the Timetable database (`timetable.db`). Importing or querying placement records never affects class timetables.

---

## 1. Opening the Placement Workspace
- Click **Placement AI** in the sidebar (or ask placement questions directly in **Unified Assistant** under **Auto** or **Placement** mode).
- Inside **Placement AI**, there are four tabs:
  1. **Agent Workspace** — Natural-language retrieval, classification, and validated dataset preview/export.
  2. **Student Database** — Excel/CSV import, manual entry, resume uploads, GitHub sync, offer history, and conflict review.
  3. **Company JDs** — Paste or upload company JDs, WhatsApp messages, emails, or screenshots.
  4. **Reports** — History of exported datasets with one-click **Rerun** against current records.

---

## 2. Importing & Managing Student Data (`Student Database`)
1. **Bulk Excel / CSV Import**:
   - Click **Import Excel / CSV** and choose your `.xlsx` or `.csv` file.
   - Review the **Import Preview** (shows rows to add, update, unchanged, duplicate rows skipped, and any academic mismatches).
   - Click **Confirm Import**. Re-importing the same file is idempotent (no duplicate students are created).
2. **Conflict Review**:
   - If an upload contains a different CGPA/percentage/arrear value for an existing register number—or two different register numbers share the exact same name—the system flags an **Open Data Conflict** instead of silently overwriting official records.
   - Choose **Keep Existing** or **Accept Incoming** to resolve.
3. **Resumes & External Evidence**:
   - Click **Resume** on any student row to upload a `.pdf`, `.docx`, `.txt`, or `.md` resume. Identical files are deduplicated via SHA-256; updated resumes are versioned (`v2`, `v3`, ...).
   - Click **Sync** (when a GitHub username is present) to inspect public repositories and `README.md` implementation evidence.
4. **Placement History & Multiple Offers**:
   - Click **Offers** on any student row to view existing offers, record a new offer (`company_name`, `role`, `CTC in LPA`, `Full-Time` / `Internship` / `Internship + PPO`), or update an offer's status (`received`, `accepted`, `declined`, `withdrawn`, `revoked`).
   - Student placement status (`unplaced`, `offer_received`, `offer_accepted`, `multiple_active_offers`, `offer_revoked`, etc.) is derived automatically from offer records.

---

## 3. Configuring Institutional Placement Policy (`Policy`)
Click **Policy** in the top bar of **Placement AI** to configure department/college rules:
- **Max Offers / Student**: Maximum active offers allowed (leave blank for no limit).
- **Min Upgrade Delta (LPA)**: Minimum package improvement required for already placed students.
- **CGPA → % Multiplier**: Only applied if explicitly configured here (the system never invents a conversion).
- **Checkboxes**:
  - *Allow placed students*
  - *Allow package upgrades*
  - *Require strictly higher CTC* (e.g., `4.5 LPA` → `6.0 LPA` qualifies; another `4.5 LPA` does not).

---

## 4. Analyzing Company Communications (`Company JDs`)
1. Open the **Company JDs** tab.
2. Paste a **formal JD**, **WhatsApp placement message**, or **recruitment email**—or upload one or more **PDF, DOCX, TXT, or screenshot images** (`.png`/`.jpg`).
3. Click **Extract Requirements**. The system separates:
   - **Academic & Skill Criteria** (CGPA, %, arrears, batch, mandatory vs preferred skills)
   - **Compensation & Placement Restrictions** (LPA/stipend, whether placed students are allowed or unplaced-only)
   - **Administrative Notes / Deadlines** (kept separate so deadlines are never treated as student eligibility rules)
   - **Conflicts / Ambiguities** (e.g., conflicting CGPA cutoffs across two uploaded documents)
4. Click **Evaluate Eligible Students** to generate a validated shortlist in the **Agent Workspace**.

---

## 5. Querying, Follow-Ups & Exporting (`Agent Workspace`)
Ask the Placement Agent natural-language questions such as:
- *"Show all unplaced students with CGPA >= 7.5 and no standing arrears."*
- *"Find students with Python backend or FastAPI project evidence."*
- *"Include placed students only if the incoming 8 LPA package is higher than their current offer."*
- *"Show only register_number, name, cgpa, existing_companies, and highest_active_lpa."*

When a validated dataset appears on the right:
- Check **Separate Excel Sheets** if you want separate tabs per classification group alongside the `Consolidated` sheet.
- Click **Export Excel** or **Export CSV** (all exports are checked for uniqueness, freshness, and formula-injection safety).
- Click **Reset Context** to clear active filters and start a fresh query.

---

## 6. Placement Constraints & Data Integrity Rules

### System-Level Hard Constraints (Always Enforced)
- **Zero fabrication:** The system never invents student records, CGPA, percentages, arrears, skills, projects, offers, or compensation.
- **Zero unintended duplicates:** Canonical `register_number` prevents duplicate students; `offer_uid` prevents duplicate offers; SHA-256 hashing prevents duplicate unchanged resume uploads; exports guarantee unique student rows per sheet.
- **Conflict preservation:** Conflicting academic marks or placement statuses are flagged in **Open Data Conflicts** rather than silently overwritten.
- **No silent conversions or assumptions:** CGPA-to-percentage conversion is applied only if configured in **Policy**. Missing values are marked **Insufficient information / Requires review** rather than treated as eligible or zero.
- **Security & privacy:** Confidential contact fields (`email`, `phone`) are redacted by default; spreadsheet formula injection (`=`, `+`, `-`, `@`) is escaped; untrusted text in resumes/JDs cannot override system rules; live LinkedIn scraping is disabled.

### Request, Policy & Preference Hierarchy
1. **Company & Institutional Policies:** Mandatory company restrictions (such as *unplaced students only*) and configured **Policy** limits (max offers per student, strict package upgrade rules, internship stipend vs full-time CTC separation) are enforced deterministically.
2. **Dynamic Request Conditions:** Thresholds you specify (CGPA, %, arrears, batch, required skills) apply strictly to that request—never hardcoded globally.
3. **Soft Preferences:** Preferred skills, internships, or certifications rank matching candidates higher without excluding students who meet all mandatory criteria.

