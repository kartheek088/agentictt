import io
from typing import Dict, List, Optional, Tuple
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from sqlalchemy.orm import Session

from backend.models import AcademicConfig, Allocation, Section, Timetable
from backend.scheduler.constraints import occupied_periods


def _fmt_12h(hhmm: str) -> str:
    try:
        hh, mm = map(int, hhmm.split(":"))
        suffix = "AM" if hh < 12 else "PM"
        h12 = hh if 1 <= hh <= 12 else (hh - 12 if hh > 12 else 12)
        return f"{h12:02d}:{mm:02d} {suffix}"
    except Exception:
        return hhmm


def export_timetable_to_excel(
    db: Session,
    timetable_id: int,
    section_id: Optional[int] = None,
) -> bytes:
    """Generate a Velammal Engineering College Form AC 04 Excel workbook (all classes or a single class)."""
    tt = db.query(Timetable).filter(Timetable.id == timetable_id).first()
    if not tt:
        raise ValueError(f"Timetable {timetable_id} not found.")

    config = db.query(AcademicConfig).first()
    college_name = config.college_name if config else "VELAMMAL ENGINEERING COLLEGE"
    aca_year = config.academic_year_label if config else "2026-2027"
    term = config.term if config else "Odd"
    working_days: List[str] = (
        config.working_days if config else ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    )
    timings_map: Dict[int, str] = {}
    if config and config.period_timings:
        for t in config.period_timings:
            timings_map[t["period"]] = f"({_fmt_12h(t['start'])} To {_fmt_12h(t['end'])})"

    breaks_by_after: Dict[int, str] = {}
    if config and config.breaks:
        for b in config.breaks:
            breaks_by_after[b["after_period"]] = b["label"].upper()
    elif config:
        breaks_by_after[config.lunch_after_period] = "LUNCH"

    wb = openpyxl.Workbook()
    default_ws = wb.active

    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF", size=9)
    break_fill = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")
    break_font = Font(bold=True, color="334155", size=9)
    lab_fill = PatternFill(start_color="EEF2FF", end_color="EEF2FF", fill_type="solid")
    legend_hdr_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
    thin_border = Border(
        left=Side(style="thin", color="64748B"),
        right=Side(style="thin", color="64748B"),
        top=Side(style="thin", color="64748B"),
        bottom=Side(style="thin", color="64748B"),
    )

    allocs_by_section: Dict[int, List[Allocation]] = {}
    for a in tt.allocations:
        allocs_by_section.setdefault(a.section_id, []).append(a)

    if section_id is not None:
        section_ids = [section_id]
    else:
        section_ids = sorted(allocs_by_section.keys()) if allocs_by_section else (tt.section_ids or [])

    sections = {s.id: s for s in db.query(Section).filter(Section.id.in_(section_ids)).all()}
    if section_id is not None and section_id not in sections:
        raise ValueError(f"Section {section_id} not found.")

    for sec_id in section_ids:
        sec = sections.get(sec_id)
        sec_periods = sec.periods_per_day if sec else 8
        sheet_title = (sec.name if sec else f"Section_{sec_id}")[:31]
        ws = wb.create_sheet(title=sheet_title)
        ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
        ws.page_setup.paperSize = ws.PAPERSIZE_A4

        col_headers = ["DAY"]
        col_specs: List[Tuple[str, int | str | None]] = []
        for p in range(1, sec_periods + 1):
            t_str = f"\n{timings_map[p]}" if p in timings_map else ""
            col_headers.append(f"{p}{t_str}")
            col_specs.append(("period", p))
            if p in breaks_by_after and p < sec_periods:
                lbl = breaks_by_after[p]
                col_headers.append(lbl)
                col_specs.append(("break", lbl))

        total_cols = len(col_headers)

        # Primary classroom for this section
        sec_allocs = allocs_by_section.get(sec_id, [])
        classroom_names = sorted(
            {
                a.room.name
                for a in sec_allocs
                if a.room and a.room.room_type == "classroom"
            }
        )
        classroom_str = ", ".join(classroom_names) if classroom_names else "—"

        # College Header (Form AC 04 layout)
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=total_cols)
        c1 = ws.cell(row=1, column=1, value=college_name)
        c1.font = Font(bold=True, size=14, color="0F172A")
        c1.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[1].height = 22

        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=total_cols)
        c2 = ws.cell(
            row=2,
            column=1,
            value='(An Autonomous Institution affiliated to Anna University, Chennai - 25)\n"Velammal New-Gen Park", Ambattur Redhills Road, Chennai - 600 066',
        )
        c2.font = Font(size=9, color="334155")
        c2.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.row_dimensions[2].height = 26

        ws.merge_cells(start_row=3, start_column=1, end_row=3, end_column=total_cols)
        c3 = ws.cell(row=3, column=1, value="CLASS TIME TABLE")
        c3.font = Font(bold=True, size=11, color="0F172A")
        c3.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[3].height = 18

        ws.merge_cells(start_row=4, start_column=1, end_row=4, end_column=total_cols)
        c4 = ws.cell(
            row=4,
            column=1,
            value=f"Class Room : {classroom_str}     |     Version : v{tt.version}     |     With Effect From : 02-07-2026",
        )
        c4.font = Font(bold=True, size=9, color="1E293B")
        c4.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[4].height = 18

        ws.merge_cells(start_row=5, start_column=1, end_row=5, end_column=total_cols)
        c5 = ws.cell(
            row=5,
            column=1,
            value=(
                f"Aca. Year : {aca_year}   |   Odd/Even : {term}   |   Batch No : {sec.batch if sec else ''}   |   "
                f"Programme : {sec.programme if sec else ''}   |   Section : {sec.name if sec else sec_id}   |   "
                f"Sem : {sec.semester if sec else ''}"
            ),
        )
        c5.font = Font(bold=True, size=9, color="334155")
        c5.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[5].height = 18

        # Grid header (row 6)
        grid_hdr_row = 6
        for c_idx, h_text in enumerate(col_headers, start=1):
            cell = ws.cell(row=grid_hdr_row, column=c_idx, value=h_text)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = thin_border
        ws.row_dimensions[grid_hdr_row].height = 30

        # Index allocations by (day, period) supporting parallel subgroups
        grid: Dict[tuple, List[Allocation]] = {}
        legend_entries: Dict[Tuple[str, str, str, str], None] = {}
        for a in sec_allocs:
            sc = (a.subject.short_code or a.subject.code) if a.subject else str(a.subject_id)
            code = a.subject.code if a.subject else str(a.subject_id)
            sname = a.subject.name if a.subject else ""
            fname = a.faculty.name if a.faculty else str(a.faculty_id)
            legend_entries[(sc, code, sname, fname)] = None
            for p in occupied_periods(a.start_period, a.duration):
                grid.setdefault((a.day, p), []).append(a)

        first_day_row = grid_hdr_row + 1
        last_day_row = first_day_row + len(working_days) - 1

        for r_offset, day in enumerate(working_days):
            row_num = first_day_row + r_offset
            ws.row_dimensions[row_num].height = 32
            day_cell = ws.cell(row=row_num, column=1, value=day.upper())
            day_cell.font = Font(bold=True, size=9, color="0F172A")
            day_cell.alignment = Alignment(horizontal="center", vertical="center")
            day_cell.border = thin_border

            for c_offset, (kind, val) in enumerate(col_specs):
                col_num = 2 + c_offset
                cell = ws.cell(row=row_num, column=col_num)
                cell.border = thin_border
                if kind == "break":
                    if r_offset == 0:
                        ws.merge_cells(
                            start_row=first_day_row,
                            start_column=col_num,
                            end_row=last_day_row,
                            end_column=col_num,
                        )
                        cell.value = " ".join(list(str(val)))
                        cell.fill = break_fill
                        cell.font = break_font
                        cell.alignment = Alignment(horizontal="center", vertical="center", text_rotation=90)
                    else:
                        cell.fill = break_fill
                    continue

                slot_allocs = grid.get((day, int(val)), [])
                if slot_allocs:
                    codes = [
                        (a.subject.short_code or a.subject.code) if a.subject else str(a.subject_id)
                        for a in slot_allocs
                    ]
                    cell.value = " / ".join(codes)
                    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                    is_lab = any(a.subject and a.subject.subject_type == "laboratory" for a in slot_allocs)
                    cell.font = Font(size=9, bold=is_lab)
                    if is_lab:
                        cell.fill = lab_fill
                else:
                    cell.value = "—"
                    cell.alignment = Alignment(horizontal="center", vertical="center")

        # Course Legend Table
        leg_start = last_day_row + 2
        course_name_end_col = max(4, total_cols - 2)
        fac_col = course_name_end_col + 1

        hdr_cells = [
            (1, "Short Code"),
            (2, "Course Code"),
            (3, "Course Name"),
            (fac_col, "Faculty Name"),
        ]
        ws.merge_cells(start_row=leg_start, start_column=3, end_row=leg_start, end_column=course_name_end_col)
        ws.merge_cells(start_row=leg_start, start_column=fac_col, end_row=leg_start, end_column=total_cols)
        for col_i in range(1, total_cols + 1):
            c = ws.cell(row=leg_start, column=col_i)
            c.fill = legend_hdr_fill
            c.border = thin_border
        for col_i, txt in hdr_cells:
            c = ws.cell(row=leg_start, column=col_i, value=txt)
            c.font = Font(bold=True, size=9, color="0F172A")
            c.alignment = Alignment(horizontal="center" if col_i <= 2 else "left", vertical="center")

        for idx, (sc, code, sname, fname) in enumerate(sorted(legend_entries.keys()), start=1):
            r = leg_start + idx
            ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=course_name_end_col)
            ws.merge_cells(start_row=r, start_column=fac_col, end_row=r, end_column=total_cols)
            for col_i in range(1, total_cols + 1):
                ws.cell(row=r, column=col_i).border = thin_border
            ws.cell(row=r, column=1, value=sc).font = Font(size=9, bold=True)
            ws.cell(row=r, column=1).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(row=r, column=2, value=code).font = Font(size=9)
            ws.cell(row=r, column=2).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(row=r, column=3, value=sname).font = Font(size=9)
            ws.cell(row=r, column=fac_col, value=fname).font = Font(size=9)

        # Class Advisor & Approvals Footer (Form AC 04)
        footer_r = leg_start + len(legend_entries) + 2
        ws.cell(
            row=footer_r,
            column=1,
            value=f"Class Advisor : {sec.class_advisor if sec else ''}",
        ).font = Font(bold=True, size=9)

        sig_r = footer_r + 2
        ws.cell(row=sig_r, column=1, value="Prepared By\nDept TT Coordinator").font = Font(size=9, bold=True)
        ws.cell(row=sig_r, column=3, value="Reviewed By\nOverall TT-Coordinator").font = Font(size=9, bold=True)
        ws.cell(row=sig_r, column=max(5, total_cols - 3), value="Approved By\nHOD").font = Font(size=9, bold=True)
        ws.cell(row=sig_r, column=max(7, total_cols - 1), value="Principal").font = Font(size=9, bold=True)
        ws.row_dimensions[sig_r].height = 28

        form_r = sig_r + 2
        ws.merge_cells(start_row=form_r, start_column=1, end_row=form_r, end_column=total_cols)
        fc = ws.cell(
            row=form_r,
            column=1,
            value="Form No. AC 04          Rev. No. 00          Effective Date : 25.06.14",
        )
        fc.font = Font(size=8, color="64748B")
        fc.alignment = Alignment(horizontal="left", vertical="center")

        ws.column_dimensions["A"].width = 14
        for c_idx in range(2, total_cols + 1):
            col_letter = openpyxl.utils.get_column_letter(c_idx)
            ws.column_dimensions[col_letter].width = 15 if col_specs[c_idx - 2][0] == "period" else 5

    if len(wb.sheetnames) > 1:
        wb.remove(default_ws)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()
