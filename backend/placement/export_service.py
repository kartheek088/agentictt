"""Validated Excel and CSV export service for Placement datasets."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import openpyxl
from openpyxl.styles import Font, PatternFill
from sqlalchemy.orm import Session

from backend.placement.models import PlacementReport
from backend.placement.security import record_audit, sanitize_spreadsheet_cell
from backend.placement.validator import validate_placement_result


def _format_cell(val: Any) -> Any:
    if val is None:
        return ""
    if isinstance(val, list):
        if val and isinstance(val[0], dict):
            rendered = "; ".join(
                str(x.get("title") or x.get("skill") or x.get("summary") or x) for x in val
            )
        else:
            rendered = ", ".join(str(x) for x in val)
        return sanitize_spreadsheet_cell(rendered)
    if isinstance(val, dict):
        return sanitize_spreadsheet_cell(str(val))
    return sanitize_spreadsheet_cell(val)


def export_placement_dataset(
    db: Session,
    *,
    session_id: str,
    title: str,
    rows: List[Dict[str, Any]],
    columns: List[str],
    export_format: str = "xlsx",
    mandatory_conditions: Optional[List[Dict[str, Any]]] = None,
    expected_dataset_hash: Optional[str] = None,
    include_confidential: bool = False,
    allow_synthetic: bool = False,
    department_id: Optional[int] = None,
    separate_sheets: bool = False,
    prompt: str = "",
    actor: str = "faculty",
) -> Tuple[bytes, str, str, PlacementReport]:
    """Validate and generate XLSX or CSV export bytes, recording report & audit log."""
    validation = validate_placement_result(
        db,
        rows=rows,
        columns=columns,
        mandatory_conditions=mandatory_conditions,
        expected_dataset_hash=expected_dataset_hash,
        include_confidential=include_confidential,
        allow_synthetic=allow_synthetic,
        department_id=department_id,
    )
    if not validation["is_valid"]:
        raise ValueError("Export blocked by validator: " + "; ".join(validation["errors"]))

    fmt = export_format.lower().strip()
    if fmt not in ("xlsx", "csv"):
        raise ValueError(f"Unsupported export format '{export_format}'. Use 'xlsx' or 'csv'.")

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([sanitize_spreadsheet_cell(c) for c in columns])
        for row in rows:
            writer.writerow([_format_cell(row.get(c)) for c in columns])
        file_bytes = buf.getvalue().encode("utf-8-sig")
        filename = f"placement_dataset_{ts}.csv"
        media_type = "text/csv"
    else:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Consolidated"

        header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
        header_font = Font(bold=True, color="FFFFFF")

        def _populate_sheet(sheet, sheet_rows: List[Dict[str, Any]]) -> None:
            seen_regs: set[str] = set()
            unique_rows: List[Dict[str, Any]] = []
            for r in sheet_rows:
                reg = str(r.get("register_number") or "")
                if reg and reg in seen_regs:
                    continue
                if reg:
                    seen_regs.add(reg)
                unique_rows.append(r)

            for col_idx, col_name in enumerate(columns, start=1):
                cell = sheet.cell(row=1, column=col_idx, value=sanitize_spreadsheet_cell(col_name))
                cell.fill = header_fill
                cell.font = header_font
            for r_idx, row in enumerate(unique_rows, start=2):
                for c_idx, col_name in enumerate(columns, start=1):
                    sheet.cell(row=r_idx, column=c_idx, value=_format_cell(row.get(col_name)))
            for col_idx, col_name in enumerate(columns, start=1):
                col_letter = openpyxl.utils.get_column_letter(col_idx)
                max_len = max([len(str(col_name))] + [len(str(_format_cell(r.get(col_name)))) for r in unique_rows[:50]])
                sheet.column_dimensions[col_letter].width = min(45, max(12, max_len + 3))

        _populate_sheet(ws, rows)

        if separate_sheets and rows:
            groups: Dict[str, List[Dict[str, Any]]] = {}
            for r in rows:
                grp = str(r.get("classification_group") or r.get("eligibility_status") or r.get("placement_status") or "Other")
                groups.setdefault(grp, []).append(r)
            if len(groups) > 1:
                for grp_name, grp_rows in groups.items():
                    safe_title = "".join(ch if ch not in r'[]:*?/\\' else '_' for ch in grp_name)[:31] or "Group"
                    if safe_title in wb.sheetnames:
                        safe_title = f"{safe_title[:27]}_{len(wb.sheetnames)}"
                    _populate_sheet(wb.create_sheet(title=safe_title), grp_rows)

        out = io.BytesIO()
        wb.save(out)
        file_bytes = out.getvalue()
        filename = f"placement_dataset_{ts}.xlsx"
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    report = PlacementReport(
        session_id=session_id,
        title=title or f"Placement Export ({len(rows)} students)",
        prompt=prompt,
        interpreted_constraints={"mandatory": mandatory_conditions or []},
        columns=columns,
        row_count=len(rows),
        export_format=fmt,
        dataset_version_hash=validation["dataset_version_hash"],
        result_snapshot=rows,
        validation_report=validation,
    )
    db.add(report)
    db.flush()
    record_audit(
        db,
        actor=actor,
        action="dataset_exported",
        target_type="placement_report",
        target_id=report.id,
        details={"format": fmt, "row_count": len(rows), "columns": columns},
    )
    db.commit()
    db.refresh(report)
    return file_bytes, filename, media_type, report
