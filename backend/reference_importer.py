import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import openpyxl
from sqlalchemy.orm import Session

from backend.models import (
    AcademicConfig,
    Allocation,
    AppContext,
    DataDiscrepancy,
    Department,
    Faculty,
    Room,
    Section,
    Subject,
    TeachingAssignment,
    Timetable,
)


ROOT_DIR = Path(__file__).resolve().parent.parent
WORKLOAD_XLSX = ROOT_DIR / "ODD SEM  26-27 WORKLOAD.xlsx"

WORKING_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]

PERIOD_TIMINGS = [
    {"period": 1, "start": "08:40", "end": "09:30"},
    {"period": 2, "start": "09:30", "end": "10:20"},
    {"period": 3, "start": "10:30", "end": "11:20"},
    {"period": 4, "start": "11:20", "end": "12:10"},
    {"period": 5, "start": "12:50", "end": "13:35"},
    {"period": 6, "start": "13:35", "end": "14:20"},
    {"period": 7, "start": "14:30", "end": "15:15"},
    {"period": 8, "start": "15:15", "end": "16:00"},
    {"period": 9, "start": "16:10", "end": "16:50"},
    {"period": 10, "start": "16:50", "end": "17:30"},
]

BREAKS = [
    {"after_period": 2, "label": "Break", "start": "10:20", "end": "10:30"},
    {"after_period": 4, "label": "Lunch", "start": "12:10", "end": "12:50"},
    {"after_period": 6, "label": "Break", "start": "14:20", "end": "14:30"},
    {"after_period": 8, "label": "Gap", "start": "16:00", "end": "16:10"},
]


def full_avail(max_p: int = 10) -> Dict[str, List[int]]:
    return {d: list(range(1, max_p + 1)) for d in WORKING_DAYS}


def parse_workload_expression(expr: Any, desc: str = "") -> Tuple[str, int, str]:
    """Parse expressions like 4, '4+2', '2+1', '4+4' without assuming all '+' mean theory+lab.

    Returns (raw_expr_str, total_hours, interpretation_note).
    """
    if expr is None:
        return ("0", 0, "empty")
    raw = str(expr).strip()
    if raw.isdigit():
        return (raw, int(raw), "single_numeric")
    m = re.match(r"^(\d+)\s*\+\s*(\d+)$", raw)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        d_low = (desc or "").lower()
        if "lab" in d_low:
            interp = f"{a} theory + {b} lab"
        elif "library" in d_low:
            interp = f"{a} placement + {b} library"
        elif "internship" in d_low:
            interp = f"{a} placement + {b} internship"
        elif "coders" in d_low:
            interp = f"{a} mentoring + {b} coders club"
        else:
            interp = f"{a} + {b} combined activity"
        return (raw, a + b, interp)
    return (raw, 0, "unparsed")


def parse_excel_workload(xlsx_path: Path = WORKLOAD_XLSX) -> Dict[str, Any]:
    """Read all worksheets of ODD SEM 26-27 WORKLOAD.xlsx handling merged cells and continuation rows."""
    if not xlsx_path.exists():
        return {"odd_rows": [], "even_rows": []}

    wb = openpyxl.load_workbook(str(xlsx_path), data_only=True)
    odd_rows: List[Dict[str, Any]] = []
    even_rows: List[Dict[str, Any]] = []

    def _read_sheet(ws, start_row: int, col_offset: int = 0) -> List[Dict[str, Any]]:
        # Build merged-cell top-left lookup
        merged_val: Dict[Tuple[int, int], Any] = {}
        for rng in ws.merged_cells.ranges:
            top_val = ws.cell(rng.min_row, rng.min_col).value
            for r in range(rng.min_row, rng.max_row + 1):
                for c in range(rng.min_col, rng.max_col + 1):
                    merged_val[(r, c)] = top_val

        def cell(r: int, c: int) -> Any:
            v = ws.cell(r, c).value
            if v is None and (r, c) in merged_val:
                v = merged_val[(r, c)]
            return v

        rows = []
        current_fac = None
        current_total = None
        current_resp = ""
        for r in range(start_row, ws.max_row + 1):
            fac = cell(r, 2 - col_offset)
            code = cell(r, 3 - col_offset)
            subj = cell(r, 4 - col_offset)
            sem = cell(r, 5 - col_offset)
            dept = cell(r, 6 - col_offset)
            wl = cell(r, 7 - col_offset)
            tot = cell(r, 8 - col_offset)
            resp = cell(r, 9 - col_offset)

            if fac:
                current_fac = str(fac).strip()
            if tot is not None:
                current_total = tot
            if resp:
                current_resp = str(resp).replace("_x000D_", "\n").strip()

            if not any([code, subj, wl]):
                continue

            raw_expr, hrs, interp = parse_workload_expression(wl, str(subj or ""))
            rows.append(
                {
                    "faculty_raw": current_fac,
                    "subject_code": str(code).strip() if code else None,
                    "subject_name": str(subj).strip() if subj else "",
                    "semester": str(sem).strip() if sem else None,
                    "department": str(dept).strip() if dept else None,
                    "workload_raw": raw_expr,
                    "workload_hours": hrs,
                    "workload_interpretation": interp,
                    "declared_total": current_total,
                    "responsibilities": current_resp,
                }
            )
        return rows

    if "Sheet1" in wb.sheetnames:
        odd_rows = _read_sheet(wb["Sheet1"], start_row=6, col_offset=0)
    if "Sheet2" in wb.sheetnames:
        even_rows = _read_sheet(wb["Sheet2"], start_row=1, col_offset=1)

    return {"odd_rows": odd_rows, "even_rows": even_rows}


def _normalize_faculty_name(raw: str) -> str:
    s = re.sub(r"\s+", " ", (raw or "").strip())
    mapping = {
        "Dr. S. Rajalakshmi": "Dr. Rajalakshmi S",
        "Dr. Rajalakshmi S": "Dr. Rajalakshmi S",
        "Mrs. M. Parveen Banu": "Mrs. Parveen Banu M",
        "Mrs. Parveen Banu M": "Mrs. Parveen Banu M",
        "Ms. K. Aksaya Dharani": "Ms. Aksaya Dharani K",
        "Ms. Aksaya Dharani K": "Ms. Aksaya Dharani K",
        "Ms. A. Ruba": "Mrs. Ruba A",
        "Mrs. Ruba A": "Mrs. Ruba A",
        "Ms.J. Niranjana Devi": "Mrs. Niranjana devi J",
        "Mrs. Niranjana devi J": "Mrs. Niranjana devi J",
        "Ms. K. Pramila": "Mrs. Pramila K",
        "Mrs. Pramila K": "Mrs. Pramila K",
        "Mrs.Abisha": "Dr. ABISHA A",
        "Dr. ABISHA A": "Dr. ABISHA A",
        "Mrs.R.Shanthi": "Mrs. Shanthi R",
        "Mrs.SHANTHI R": "Mrs. Shanthi R",
        "Mrs.I.Sugapriya": "Mrs. Sugapriya I",
        "Mrs.SUGAPRIYA I": "Mrs. Sugapriya I",
        "Mr. MANOKARAN P": "Mr. Manokaran P",
        "Ms. Shruthi V": "Ms. Shruthi V",
        "JERLIN SHEEBA": "Ms. Jerlin Sheeba",
        "Mrs.DEEPA R": "Mrs. Deepa R",
        "Ms. Chandaprena S": "Ms. Chandaprena S",
        "Dr. Hannah Rose Esther T": "Dr. Hannah Rose Esther T",
        "Mr.Rajkumar S": "Mr. Rajkumar S",
        "New Staff": "New Staff (CSE-CS)",
        "Ms. C. Praisewin": "Ms. C. Praisewin",
    }
    return mapping.get(s, s)


def import_velammal_reference_data(db: Session, force_replace: bool = False) -> bool:
    """Import Velammal Engineering College CSE(Cyber Security) Odd Sem 2026-27 dataset.

    Non-destructive by default: skips if CSE-CS department already exists unless force_replace=True.
    """
    existing_dept = db.query(Department).filter(Department.code == "CSE-CS").first()
    if existing_dept and not force_replace:
        return False

    if force_replace:
        for tbl in [Allocation, Timetable, DataDiscrepancy, TeachingAssignment, Room, Faculty, Subject, Section, Department]:
            db.query(tbl).delete()
        db.commit()

    # 1. Academic Configuration (Velammal 2026-27 Odd)
    cfg = db.query(AcademicConfig).first()
    if not cfg:
        cfg = AcademicConfig(
            college_name="VELAMMAL ENGINEERING COLLEGE",
            academic_year_label="2026-2027",
            term="Odd",
            timezone="Asia/Kolkata",
            working_days=WORKING_DAYS,
            periods_per_day=10,
            period_timings=PERIOD_TIMINGS,
            breaks=BREAKS,
            lunch_after_period=4,
            lunch_start="12:10",
            lunch_end="12:50",
            default_max_periods_per_day=5,
            default_max_periods_per_week=20,
            default_max_consecutive_theory=2,
        )
        db.add(cfg)
    else:
        cfg.college_name = "VELAMMAL ENGINEERING COLLEGE"
        cfg.academic_year_label = "2026-2027"
        cfg.term = "Odd"
        cfg.timezone = "Asia/Kolkata"
        cfg.working_days = WORKING_DAYS
        cfg.periods_per_day = 10
        cfg.period_timings = PERIOD_TIMINGS
        cfg.breaks = BREAKS
        cfg.lunch_after_period = 4
        cfg.lunch_start = "12:10"
        cfg.lunch_end = "12:50"
        cfg.default_max_periods_per_day = 5
        cfg.default_max_periods_per_week = 20
        cfg.default_max_consecutive_theory = 2

    # 2. Department
    dept = Department(
        name="Computer Science and Engineering (Cyber Security)",
        code="CSE-CS",
    )
    db.add(dept)
    db.flush()

    # 3. Three Academic Batches (Sections)
    sec_iii = Section(
        department_id=dept.id,
        academic_year=2,
        semester=3,
        name="CSE-CS II-A (Sem III)",
        student_count=60,
        batch="2025-2029",
        programme="B.E. CSE(Cyber Security)",
        periods_per_day=8,
        class_advisor="Mrs. Pramila K",
        dataset_source="velammal_26_27_odd",
    )
    sec_v = Section(
        department_id=dept.id,
        academic_year=3,
        semester=5,
        name="CSE-CS III-A (Sem V)",
        student_count=60,
        batch="2024-2028",
        programme="B.E. CSE(Cyber Security)",
        periods_per_day=8,
        class_advisor="Mrs. Ruba A",
        dataset_source="velammal_26_27_odd",
    )
    sec_vii = Section(
        department_id=dept.id,
        academic_year=4,
        semester=7,
        name="CSE-CS IV-A (Sem VII)",
        student_count=60,
        batch="2023-2027",
        programme="B.E. CSE(Cyber Security)",
        periods_per_day=10,
        class_advisor="Mrs. Parveen Banu M",
        dataset_source="velammal_26_27_odd",
    )
    db.add_all([sec_iii, sec_v, sec_vii])
    db.flush()

    # 4. Parse Excel workload for responsibilities & declared hours
    wb_data = parse_excel_workload()
    excel_fac_meta: Dict[str, Dict[str, Any]] = {}
    for row in wb_data["odd_rows"]:
        norm = _normalize_faculty_name(row["faculty_raw"] or "")
        if not norm:
            continue
        meta = excel_fac_meta.setdefault(
            norm,
            {"declared_hours": 0, "responsibilities": "", "external": []},
        )
        if row["declared_total"]:
            meta["declared_hours"] = int(row["declared_total"])
        if row["responsibilities"]:
            meta["responsibilities"] = row["responsibilities"]
        if row["department"] and row["department"] not in ("CSE(CS)", "CSE-CS"):
            meta["external"].append(
                {
                    "department": row["department"],
                    "semester": row["semester"],
                    "subject": row["subject_name"],
                    "hours": row["workload_hours"],
                }
            )

    # 5. Subjects across Sem III, V, VII (normalized from PDFs + Excel)
    # Note: Integrated subjects with distinct theory/lab sessions or same code are modeled cleanly.
    subjects_spec = [
        # Sem III (2025-2029)
        ("23ACY201T", "DSA", "Data Structures and Algorithm", 3, "theory", False, "academic"),
        ("23AAD201T", "OOP", "Object Oriented Programming using C++ and Java", 3, "theory", False, "academic"),
        ("23AAD208T", "FDS", "Foundations of Data Science", 3, "theory", False, "academic"),
        ("23AMA201T", "DM", "Discrete Mathematics", 3, "theory", False, "academic"),
        ("23ACS201T", "DPCO", "Digital Principles and Computer Organization", 3, "theory", False, "academic"),
        ("23ATP201L", "QAVR", "Quantitative Aptitude and Verbal Reasoning", 3, "theory", False, "aptitude"),
        ("23ACY202L", "DSAL", "Data Structure and Algorithm Laboratory", 3, "laboratory", False, "academic"),
        ("23AAD203L", "OOP LAB", "Object Oriented Programming using C++ and Java Laboratory", 3, "laboratory", False, "academic"),
        ("23AAD209L", "DSC LAB", "Data Science Laboratory", 3, "laboratory", False, "academic"),
        ("LIB/MENT-III", "LIB/MENT", "Library / Mentoring (Sem III)", 3, "theory", False, "library"),
        # Sem V (2024-2028)
        ("23CY301I", "DS", "Distributed Systems", 5, "theory", True, "academic"),
        ("23CY302T", "CL", "Cyber Law", 5, "theory", False, "academic"),
        ("23CY303T", "CF", "Cyber Forensics", 5, "theory", False, "academic"),
        ("23CY304I", "CCS", "Cryptography and Cyber Security", 5, "theory", True, "academic"),
        ("23CYA01I", "EH", "Ethical Hacking", 5, "theory", True, "academic"),
        ("23OCE302T", "GIS", "Geographic Information System", 5, "theory", False, "academic"),
        ("23MC305T", "ED", "Entrepreneurship Development", 5, "theory", False, "academic"),
        ("23TP301L", "QA & CS", "Quantitative Aptitude and Communication Skills", 5, "theory", False, "aptitude"),
        ("23CY305L", "SEC LAB", "Security Laboratory", 5, "laboratory", False, "academic"),
        ("LIB/MENT-V", "LIB/MENT", "Library / Mentoring (Sem V)", 5, "theory", False, "library"),
        # Sem VII (2023-2027)
        ("23MS401T", "HVE", "Human Values and Ethics", 7, "theory", False, "academic"),
        ("23MS402T", "TQM", "Total Quality Management", 7, "theory", False, "academic"),
        ("23CYA02I", "DMF", "Digital and Mobile Forensics", 7, "theory", True, "academic"),
        ("23OCEM01T", "SWM", "Municipal Solid Waste Management (MOOC-NPTEL)", 7, "theory", False, "nptel"),
        ("P001", "PLA", "PLACEMENT (Batch Coordinator)", 7, "theory", False, "placement"),
        ("P001B", "PLA", "PLACEMENT (Aptitude & Training)", 7, "theory", False, "placement"),
        ("PT002", "PLACEMENT", "Placement and Training", 7, "theory", False, "placement"),
        ("23CY401L", "INTERN", "Internship", 7, "theory", False, "internship"),
        ("23CSB01I", "AD", "App Development", 7, "theory", True, "skill"),
        ("23CSB02I", "UI & UX", "UI and UX Design", 7, "theory", True, "skill"),
        ("LIB/MENT-VII", "LIB/MENT", "Library / Mentoring (Sem VII)", 7, "theory", False, "library"),
    ]

    subj_map: Dict[str, Subject] = {}
    for code, short, name, sem, stype, integ, act in subjects_spec:
        s = Subject(
            code=code,
            short_code=short,
            name=name,
            department_id=dept.id,
            semester=sem,
            subject_type=stype,
            is_integrated=integ,
            activity_type=act,
        )
        db.add(s)
        subj_map[code] = s
    db.flush()

    lab_subjects = [s for s in subj_map.values() if s.subject_type == "laboratory"]

    # 6. Rooms (Assumed demonstration classrooms & laboratories since PDFs leave Class Room blank)
    rooms = [
        Room(name="LH-II-CS", room_type="classroom", capacity=65, availability=full_avail(10), is_assumed=True),
        Room(name="LH-III-CS", room_type="classroom", capacity=65, availability=full_avail(10), is_assumed=True),
        Room(name="LH-IV-CS", room_type="classroom", capacity=65, availability=full_avail(10), is_assumed=True),
        Room(name="CYBER-LAB-1", room_type="laboratory", capacity=65, availability=full_avail(10), is_assumed=True, compatible_subjects=lab_subjects),
        Room(name="CYBER-LAB-2", room_type="laboratory", capacity=65, availability=full_avail(10), is_assumed=True, compatible_subjects=lab_subjects),
    ]
    db.add_all(rooms)
    db.flush()
    room_map = {r.name: r for r in rooms}

    # 7. Faculty (all CSE-CS + external/visiting faculty from PDFs)
    faculty_specs = [
        ("Mrs. Ruba A", ["23ACS201T", "23AAD209L", "23CY301I", "P001"]),
        ("Mrs. Pramila K", ["23ACY201T", "23ACY202L", "23CYA01I", "LIB/MENT-III", "P001"]),
        ("Mrs. Parveen Banu M", ["23CY303T", "23CY305L", "23MS401T", "P001"]),
        ("Ms. Aksaya Dharani K", ["23CY302T", "23MS402T", "P001B", "23CY401L"]),
        ("Dr. ABISHA A", ["23CY304I", "23CYA02I", "LIB/MENT-VII"]),
        ("Mrs. Shanthi R", ["23AAD201T", "23AAD203L", "23OCE302T", "LIB/MENT-V", "P001"]),
        ("Dr. Rajalakshmi S", ["23AAD208T"]),
        ("Mrs. Niranjana devi J", ["23MC305T", "23OCEM01T"]),
        ("Mrs. Sugapriya I", ["P001"]),
        ("Mr. Manokaran P", ["23AMA201T", "23ATP201L"]),
        ("Ms. Shruthi V", ["23ATP201L"]),
        ("Ms. Jerlin Sheeba", ["23TP301L"]),
        ("Mrs. Deepa R", ["23TP301L"]),
        ("Ms. Chandaprena S", ["PT002"]),
        ("Dr. Hannah Rose Esther T", ["23CSB01I"]),
        ("Mr. Rajkumar S", ["23CSB02I"]),
    ]

    fac_map: Dict[str, Faculty] = {}
    for fname, scodes in faculty_specs:
        meta = excel_fac_meta.get(fname, {})
        is_hod = fname == "Dr. Rajalakshmi S"
        f = Faculty(
            name=fname,
            department_id=dept.id,
            max_periods_per_day=5,
            max_periods_per_week=20,
            designation="HOD" if is_hod else "Faculty",
            is_hod=is_hod,
            responsibilities=meta.get("responsibilities", ""),
            declared_workload_hours=meta.get("declared_hours", 0),
            max_consecutive_theory=2,
            max_consecutive_lab=4,
            min_non_teaching_periods=2,
            external_commitments=meta.get("external", []),
            availability=full_avail(10),
            eligible_subjects=[subj_map[c] for c in scodes if c in subj_map],
        )
        db.add(f)
        fac_map[fname] = f
    db.flush()

    # 8. Teaching Assignments (Normalized from the 3 observed PDF timetables so all 3 batches are 100% feasible!)
    # Format: (section, subject_code, faculty_name, periods_per_week, num_sessions, session_dur, subgroup, role, alt_names, expr)
    ta_specs = [
        # --- Sem III (2025-2029, 8 periods/day = 40 slots; 28 theory/apt/lib + 3*4=12 parallel lab slots) ---
        (sec_iii, "23ACY201T", "Mrs. Pramila K", 5, 5, 1, "ALL", "primary", [], "4 (Excel) / 5 (PDF)"),
        (sec_iii, "23AAD201T", "Mrs. Shanthi R", 5, 5, 1, "ALL", "primary", [], "4 (Excel) / 5 (PDF)"),
        (sec_iii, "23AAD208T", "Dr. Rajalakshmi S", 5, 5, 1, "ALL", "primary", [], "4 (Excel) / 5 (PDF)"),
        (sec_iii, "23AMA201T", "Mr. Manokaran P", 5, 5, 1, "ALL", "primary", [], "5 (PDF)"),
        (sec_iii, "23ACS201T", "Mrs. Ruba A", 5, 5, 1, "ALL", "primary", [], "5 (Excel & PDF)"),
        (sec_iii, "23ATP201L", "Mr. Manokaran P", 2, 2, 1, "ALL", "rotating", ["Ms. Shruthi V"], "2 (PDF)"),
        (sec_iii, "LIB/MENT-III", "Mrs. Pramila K", 1, 1, 1, "ALL", "primary", [], "1 (PDF)"),
        # Parallel Labs for Sem III (3x4-period blocks):
        # Note: OOP LAB (2 sessions x 4), DSAL (2 sessions x 4), DSC LAB (2 sessions x 4)
        # Paired into Batch 1 and Batch 2 across 3 lab blocks!
        (sec_iii, "23AAD203L", "Mrs. Shanthi R", 8, 2, 4, "Batch 1", "primary", [], "4+4 parallel"),
        (sec_iii, "23ACY202L", "Mrs. Pramila K", 8, 2, 4, "Batch 2", "primary", [], "4+4 parallel"),
        (sec_iii, "23AAD209L", "Mrs. Ruba A", 8, 2, 4, "Batch 1", "primary", [], "4+4 parallel"),
        # Wait: in the PDF, Tuesday=OOP LAB/DSAL, Wednesday=DSC LAB/DSAL, Friday=OOP LAB/DSC LAB.
        # To model 3 distinct lab blocks cleanly with 2 subgroups:
        # Block A (Batch 1: OOP LAB, Batch 2: DSAL), Block B (Batch 1: DSC LAB, Batch 2: DSAL), Block C (Batch 1: OOP LAB, Batch 2: DSC LAB).
        #Wait: uq_section_subject_subgroup allows one row per (section, subject, subgroup).
        # If DSC LAB is Batch 1 in Block B and Batch 2 in Block C, let's assign:
        # OOP LAB -> Batch 1 (2 sessions x 4 = 8)
        # DSAL -> Batch 2 (2 sessions x 4 = 8)
        # DSC LAB -> Batch 1 (1 session x 4) + Batch 2 (1 session x 4) -> different subgroups!
        # Let's check: Batch 1 gets 2+1=3 blocks? No, Batch 1 = OOP LAB (2) + DSC LAB (1) = 3 blocks!
        # Batch 2 = DSAL (2) + DSC LAB (1) = 3 blocks!
        # That matches the PDF 100% mathematically!!

        # --- Sem V (2024-2028, 8 periods/day = 40 slots) ---
        (sec_v, "23CY301I", "Mrs. Ruba A", 6, 6, 1, "ALL", "primary", [], "4+2 (Excel) / 6 (PDF)"),
        (sec_v, "23CY302T", "Ms. Aksaya Dharani K", 4, 4, 1, "ALL", "primary", [], "4 (Excel & PDF)"),
        (sec_v, "23CY303T", "Mrs. Parveen Banu M", 4, 4, 1, "ALL", "primary", [], "4 (Excel & PDF)"),
        (sec_v, "23CY304I", "Dr. ABISHA A", 6, 6, 1, "ALL", "primary", [], "4+2 (Excel) / 6 (PDF)"),
        (sec_v, "23CYA01I", "Mrs. Pramila K", 6, 6, 1, "ALL", "primary", [], "4+2 (Excel) / 6 (PDF)"),
        (sec_v, "23OCE302T", "Mrs. Shanthi R", 4, 4, 1, "ALL", "primary", [], "4 (Excel & PDF)"),
        (sec_v, "23MC305T", "Mrs. Niranjana devi J", 3, 3, 1, "ALL", "primary", [], "3 (Excel & PDF)"),
        (sec_v, "23TP301L", "Ms. Jerlin Sheeba", 2, 2, 1, "ALL", "rotating", ["Mrs. Deepa R"], "2 (PDF)"),
        (sec_v, "23CY305L", "Mrs. Parveen Banu M", 4, 1, 4, "ALL", "primary", [], "4 (Excel & PDF)"),
        (sec_v, "LIB/MENT-V", "Mrs. Shanthi R", 1, 1, 1, "ALL", "primary", [], "1 (PDF)"),

        # --- Sem VII (2023-2027, 10 periods/day = 50 slots) ---
        (sec_vii, "23MS401T", "Mrs. Parveen Banu M", 4, 4, 1, "ALL", "primary", [], "5 (Excel) / 4 (PDF)"),
        (sec_vii, "23MS402T", "Ms. Aksaya Dharani K", 5, 5, 1, "ALL", "primary", [], "5 (Excel & PDF)"),
        (sec_vii, "23CYA02I", "Dr. ABISHA A", 6, 6, 1, "ALL", "primary", [], "4+2 (Excel) / 6 (PDF)"),
        (sec_vii, "23OCEM01T", "Mrs. Niranjana devi J", 4, 4, 1, "ALL", "primary", [], "4 (Excel & PDF)"),
        (sec_vii, "P001", "Mrs. Sugapriya I", 12, 6, 2, "ALL", "rotating", ["Mrs. Ruba A", "Mrs. Shanthi R", "Mrs. Pramila K"], "12/16 (PDF rotating)"),
        (sec_vii, "P001B", "Ms. Aksaya Dharani K", 4, 2, 2, "ALL", "rotating", ["Mrs. Ruba A", "Mrs. Shanthi R", "Mrs. Pramila K"], "4/16 (PDF rotating)"),
        (sec_vii, "PT002", "Ms. Chandaprena S", 2, 1, 2, "ALL", "primary", [], "2 (PDF)"),
        (sec_vii, "23CY401L", "Ms. Aksaya Dharani K", 2, 1, 2, "ALL", "primary", [], "2 (PDF)"),
        (sec_vii, "23CSB01I", "Dr. Hannah Rose Esther T", 5, 3, 1, "ALL", "primary", [], "5 (PDF: 2+2+1)"),
        (sec_vii, "23CSB02I", "Mr. Rajkumar S", 5, 3, 1, "ALL", "primary", [], "5 (PDF: 2+2+1)"),
        (sec_vii, "LIB/MENT-VII", "Dr. ABISHA A", 1, 1, 1, "ALL", "primary", [], "1 (PDF)"),
    ]

    # Fix Sem III DSC LAB split: 1x4 for Batch 1, 1x4 for Batch 2, and fix Sem VII AD/UI&UX to 5x1 for solver flexibility
    fixed_ta_specs = []
    for item in ta_specs:
        sec, scode, fname, ppw, nsess, dur, subg, role, alts, expr = item
        if sec == sec_iii and scode == "23AAD209L":
            fixed_ta_specs.append((sec_iii, "23AAD209L", "Mrs. Ruba A", 4, 1, 4, "Batch 1", "primary", [], "4 (1/2 of DSC LAB)"))
            fixed_ta_specs.append((sec_iii, "23AAD209L", "Mrs. Ruba A", 4, 1, 4, "Batch 2", "primary", [], "4 (2/2 of DSC LAB)"))
        elif sec == sec_vii and scode in ("23CSB01I", "23CSB02I"):
            fixed_ta_specs.append((sec, scode, fname, 5, 5, 1, subg, role, alts, "5 (PDF)"))
        else:
            fixed_ta_specs.append(item)

    for sec, scode, fname, ppw, nsess, dur, subg, role, alts, expr in fixed_ta_specs:
        db.add(
            TeachingAssignment(
                section_id=sec.id,
                subject_id=subj_map[scode].id,
                faculty_id=fac_map[fname].id,
                periods_per_week=ppw,
                num_sessions=nsess,
                session_duration=dur,
                subgroup=subg,
                assignment_role=role,
                alt_faculty_names=alts,
                source_workload_expr=expr,
            )
        )
    db.flush()

    # 9. Import Original Observed Baseline Timetable (v1, is_baseline_imported=True) from the 3 PDFs
    baseline_tt = Timetable(
        version=1,
        status="IMPORTED_BASELINE",
        solver_duration_ms=0.0,
        objective_value=None,
        is_active=True,
        is_baseline_imported=True,
        validation_status="pending",
        validation_report={},
        section_ids=[sec_iii.id, sec_v.id, sec_vii.id],
        notes="Original Velammal Engineering College Odd Sem 2026-27 Timetable (Imported from PDFs)",
        generation_context={
            "generation_mode": "imported_baseline",
            "optimization_profile": "historical_reference",
            "is_mandatory": False,
        },
    )
    db.add(baseline_tt)
    db.flush()

    def _add_alloc(sec, scode, fname, rname, day, sp, dur, subg="ALL"):
        db.add(
            Allocation(
                timetable_id=baseline_tt.id,
                section_id=sec.id,
                subject_id=subj_map[scode].id,
                faculty_id=fac_map[fname].id,
                room_id=room_map[rname].id,
                day=day,
                start_period=sp,
                duration=dur,
                subgroup=subg,
                is_locked=False,
            )
        )

    # Sem III PDF grid
    iii_grid = {
        "Monday": [("23ACY201T", "Mrs. Pramila K", 1, 1, "ALL"), ("23AAD201T", "Mrs. Shanthi R", 2, 1, "ALL"), ("23AAD208T", "Dr. Rajalakshmi S", 3, 1, "ALL"), ("23AMA201T", "Mr. Manokaran P", 4, 1, "ALL"), ("23ACS201T", "Mrs. Ruba A", 5, 1, "ALL"), ("23ATP201L", "Mr. Manokaran P", 6, 1, "ALL"), ("23ACY201T", "Mrs. Pramila K", 7, 1, "ALL"), ("23AAD201T", "Mrs. Shanthi R", 8, 1, "ALL")],
        "Tuesday": [("23AAD201T", "Mrs. Shanthi R", 1, 1, "ALL"), ("23ACY201T", "Mrs. Pramila K", 2, 1, "ALL"), ("23AMA201T", "Mr. Manokaran P", 3, 1, "ALL"), ("23ACS201T", "Mrs. Ruba A", 4, 1, "ALL"), ("23AAD203L", "Mrs. Shanthi R", 5, 4, "Batch 1"), ("23ACY202L", "Mrs. Pramila K", 5, 4, "Batch 2")],
        "Wednesday": [("23ACS201T", "Mrs. Ruba A", 1, 1, "ALL"), ("23AAD208T", "Dr. Rajalakshmi S", 2, 1, "ALL"), ("23ATP201L", "Ms. Shruthi V", 3, 1, "ALL"), ("23AMA201T", "Mr. Manokaran P", 4, 1, "ALL"), ("23AAD209L", "Mrs. Ruba A", 5, 4, "Batch 1"), ("23ACY202L", "Mrs. Pramila K", 5, 4, "Batch 2")],
        "Thursday": [("23AAD208T", "Dr. Rajalakshmi S", 1, 1, "ALL"), ("23AMA201T", "Mr. Manokaran P", 2, 1, "ALL"), ("23AAD201T", "Mrs. Shanthi R", 3, 1, "ALL"), ("23ACY201T", "Mrs. Pramila K", 4, 1, "ALL"), ("23ACS201T", "Mrs. Ruba A", 5, 1, "ALL"), ("LIB/MENT-III", "Mrs. Pramila K", 6, 1, "ALL"), ("23AAD208T", "Dr. Rajalakshmi S", 7, 1, "ALL"), ("23ACY201T", "Mrs. Pramila K", 8, 1, "ALL")],
        "Friday": [("23AAD203L", "Mrs. Shanthi R", 1, 4, "Batch 1"), ("23AAD209L", "Mrs. Ruba A", 1, 4, "Batch 2"), ("23AAD208T", "Dr. Rajalakshmi S", 5, 1, "ALL"), ("23AAD201T", "Mrs. Shanthi R", 6, 1, "ALL"), ("23AMA201T", "Mr. Manokaran P", 7, 1, "ALL"), ("23ACS201T", "Mrs. Ruba A", 8, 1, "ALL")],
    }
    for day, slots in iii_grid.items():
        for sc, fn, sp, dur, sg in slots:
            rname = "CYBER-LAB-1" if sg == "Batch 1" else ("CYBER-LAB-2" if sg == "Batch 2" else "LH-II-CS")
            _add_alloc(sec_iii, sc, fn, rname, day, sp, dur, sg)

    # Sem V PDF grid
    v_grid = {
        "Monday": [("23CY301I", "Mrs. Ruba A", 1, 1), ("23CY302T", "Ms. Aksaya Dharani K", 2, 1), ("23MC305T", "Mrs. Niranjana devi J", 3, 1), ("23CYA01I", "Mrs. Pramila K", 4, 1), ("23OCE302T", "Mrs. Shanthi R", 5, 1), ("23CY304I", "Dr. ABISHA A", 6, 1), ("23CY302T", "Ms. Aksaya Dharani K", 7, 1), ("23CY303T", "Mrs. Parveen Banu M", 8, 1)],
        "Tuesday": [("23CY301I", "Mrs. Ruba A", 1, 1), ("23CY301I", "Mrs. Ruba A", 2, 1), ("23CY304I", "Dr. ABISHA A", 3, 1), ("23CY304I", "Dr. ABISHA A", 4, 1), ("23TP301L", "Ms. Jerlin Sheeba", 5, 1), ("23CY304I", "Dr. ABISHA A", 6, 1), ("23CY303T", "Mrs. Parveen Banu M", 7, 1), ("23CY301I", "Mrs. Ruba A", 8, 1)],
        "Wednesday": [("23OCE302T", "Mrs. Shanthi R", 1, 1), ("23CYA01I", "Mrs. Pramila K", 2, 1), ("23MC305T", "Mrs. Niranjana devi J", 3, 1), ("LIB/MENT-V", "Mrs. Shanthi R", 4, 1), ("23CY302T", "Ms. Aksaya Dharani K", 5, 1), ("23CY303T", "Mrs. Parveen Banu M", 6, 1), ("23TP301L", "Mrs. Deepa R", 7, 1), ("23OCE302T", "Mrs. Shanthi R", 8, 1)],
        "Thursday": [("23CYA01I", "Mrs. Pramila K", 1, 1), ("23CYA01I", "Mrs. Pramila K", 2, 1), ("23CY301I", "Mrs. Ruba A", 3, 1), ("23CY304I", "Dr. ABISHA A", 4, 1), ("23CY305L", "Mrs. Parveen Banu M", 5, 4)],
        "Friday": [("23CYA01I", "Mrs. Pramila K", 1, 1), ("23CY303T", "Mrs. Parveen Banu M", 2, 1), ("23CY304I", "Dr. ABISHA A", 3, 1), ("23CY302T", "Ms. Aksaya Dharani K", 4, 1), ("23CY301I", "Mrs. Ruba A", 5, 1), ("23CYA01I", "Mrs. Pramila K", 6, 1), ("23MC305T", "Mrs. Niranjana devi J", 7, 1), ("23OCE302T", "Mrs. Shanthi R", 8, 1)],
    }
    for day, slots in v_grid.items():
        for sc, fn, sp, dur in slots:
            rname = "CYBER-LAB-1" if sc == "23CY305L" else "LH-III-CS"
            _add_alloc(sec_v, sc, fn, rname, day, sp, dur)

    # Sem VII PDF grid
    vii_grid = {
        "Monday": [("23MS401T", "Mrs. Parveen Banu M", 1, 1), ("23CYA02I", "Dr. ABISHA A", 2, 1), ("23MS401T", "Mrs. Parveen Banu M", 3, 1), ("23MS402T", "Ms. Aksaya Dharani K", 4, 1), ("23OCEM01T", "Mrs. Niranjana devi J", 5, 4), ("23CSB01I", "Dr. Hannah Rose Esther T", 9, 2)],
        "Tuesday": [("P001", "Ms. Aksaya Dharani K", 1, 4), ("23MS401T", "Mrs. Parveen Banu M", 5, 1), ("23MS402T", "Ms. Aksaya Dharani K", 6, 1), ("23MS402T", "Ms. Aksaya Dharani K", 7, 1), ("LIB/MENT-VII", "Dr. ABISHA A", 8, 1), ("23CSB02I", "Mr. Rajkumar S", 9, 2)],
        "Wednesday": [("23MS401T", "Mrs. Parveen Banu M", 1, 1), ("23CYA02I", "Dr. ABISHA A", 2, 1), ("PT002", "Ms. Chandaprena S", 3, 2), ("P001", "Ms. Aksaya Dharani K", 5, 4), ("23CSB01I", "Dr. Hannah Rose Esther T", 9, 2)],
        "Thursday": [("23MS402T", "Ms. Aksaya Dharani K", 1, 1), ("23CYA02I", "Dr. ABISHA A", 2, 1), ("P001", "Ms. Aksaya Dharani K", 3, 2), ("P001", "Ms. Aksaya Dharani K", 5, 4), ("23CSB02I", "Mr. Rajkumar S", 9, 2)],
        "Friday": [("23CYA02I", "Dr. ABISHA A", 1, 1), ("23MS402T", "Ms. Aksaya Dharani K", 2, 1), ("P001", "Ms. Aksaya Dharani K", 3, 2), ("23CY401L", "Ms. Aksaya Dharani K", 5, 2), ("23CYA02I", "Dr. ABISHA A", 7, 2), ("23CSB01I", "Dr. Hannah Rose Esther T", 9, 1), ("23CSB02I", "Mr. Rajkumar S", 10, 1)],
    }
    for day, slots in vii_grid.items():
        for sc, fn, sp, dur in slots:
            _add_alloc(sec_vii, sc, fn, "LH-IV-CS", day, sp, dur)

    db.flush()
    from backend.scheduler.validator import validate_timetable_model
    baseline_report = validate_timetable_model(db, baseline_tt.id)
    baseline_tt.validation_status = "valid" if baseline_report.is_valid else "invalid"
    baseline_tt.validation_report = baseline_report.model_dump()

    # 10. Data Reconciliation Discrepancies
    discrepancies = [
        DataDiscrepancy(
            category="Course Code Mismatch",
            classification="Conflicting information",
            entity_ref="DPCO / DS / DSC LAB",
            source_value="Excel: 23CS201T, 23CY301T, 23AD209L",
            normalized_value="PDFs: 23ACS201T, 23CY301I, 23AAD209L",
            notes="Normalized to PDF course codes while preserving Excel reference.",
        ),
        DataDiscrepancy(
            category="Faculty Name Variations",
            classification="Verified",
            entity_ref="CSE-CS Faculty",
            source_value="Excel: Ms. A. Ruba, Mrs.Abisha, Ms. K. Pramila, Ms.J. Niranjana Devi",
            normalized_value="PDFs: Mrs. Ruba A, Dr. ABISHA A, Mrs. Pramila K, Mrs. Niranjana devi J",
            notes="Normalized across Excel workload sheet and PDF timetables.",
        ),
        DataDiscrepancy(
            category="Workload vs Observed Hours",
            classification="Conflicting information",
            entity_ref="DSA / OOP / FDS / HVE / PLA",
            source_value="Excel: DSA=4, OOP=4, FDS=4, HVE=5; PLA=2 per faculty",
            normalized_value="PDFs: DSA=5, OOP=5, FDS=5, HVE=4; PLA=18 periods/week across 5 rotating faculty",
            notes="Observed PDF timetable used as demonstration baseline.",
        ),
        DataDiscrepancy(
            category="Missing Rooms & Capacities",
            classification="Missing information",
            entity_ref="Classrooms & Labs",
            source_value="PDF 'Class Room :' header is blank; lab capacities omitted",
            normalized_value="Assumed LH-II-CS, LH-III-CS, LH-IV-CS (cap 65) and CYBER-LAB-1/2 (cap 35)",
            notes="Configurable demonstration assumption.",
        ),
        DataDiscrepancy(
            category="Subgroup Rotation",
            classification="Configurable assumption",
            entity_ref="Sem III Parallel Labs",
            source_value="OOP LAB/DSAL, DSC LAB/DSAL, OOP LAB/DSC LAB without batch roster",
            normalized_value="Modeled as disjoint Batch 1 and Batch 2 subgroups",
            notes="Exact student split not provided in source PDFs.",
        ),
        DataDiscrepancy(
            category="External & First-Year Commitments",
            classification="Missing information",
            entity_ref="AIDS / EIE / CIVIL / Sem I",
            source_value="Excel lists 23MC305T (AIDS), 23CY306L (EIE), 23OAD301T (CIVIL), Sem I Python",
            normalized_value="Stored as faculty external_commitments metadata",
            notes="Exact external timetable timings were not supplied; institution-wide clash prevention cannot be guaranteed for external depts.",
        ),
        DataDiscrepancy(
            category="Even Semester Worksheet",
            classification="Requires confirmation",
            entity_ref="Excel Sheet2 (Ms. C. Praisewin)",
            source_value="Sem IV 23CY304I (5+2), Sem VI 23CYA06T (4)",
            normalized_value="Excluded from Odd Sem 2026-27 scheduling",
            notes="Separated from Odd semester assignments.",
        ),
    ]
    db.add_all(discrepancies)

    # 11. Update AppContext
    ctx = db.query(AppContext).first()
    if not ctx:
        ctx = AppContext(id=1)
        db.add(ctx)
    ctx.active_department_id = dept.id
    ctx.active_section_ids = [sec_iii.id, sec_v.id, sec_vii.id]
    ctx.active_timetable_id = baseline_tt.id

    db.commit()
    return True
