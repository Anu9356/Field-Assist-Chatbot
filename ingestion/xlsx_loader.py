# ingestion/xlsx_loader.py
"""
Excel (.xlsx) ingestion.

Each sheet produces:
  1. One SUMMARY chunk per sheet — natural language, highlights key values.
  2. One ROW chunk per data row — header always prepended, never split.
"""

import time
import datetime
from pathlib import Path
from typing import List, Dict, Any
from collections import defaultdict

from api.logger import get_logger

logger = get_logger("ingestion.xlsx_loader")


def _cell_str(val) -> str:
    """Normalize Excel cell values into plain strings."""
    if val is None:
        return ""
    # Normalise date/datetime to ISO string (openpyxl returns these for date cells)
    if isinstance(val, (datetime.date, datetime.datetime)):
        return val.isoformat()[:10]
    s = str(val).strip()
    if s.startswith("="):
        return ""
    return s


def _compute_next_due(last_inspection_str: str, interval_days: int = 180) -> str:
    """Return ISO date string for last_inspection + interval_days, or '' on failure."""
    if not last_inspection_str:
        return ""
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d"):
        try:
            base = datetime.datetime.strptime(last_inspection_str[:10], fmt).date()
            return (base + datetime.timedelta(days=interval_days)).isoformat()
        except ValueError:
            continue
    return ""


def _make_nl_row(header: List[str], row: List[str]) -> str:
    """Convert a header+row pair into a natural-language sentence for embedding."""
    parts = []
    for h, v in zip(header, row):
        if v and v not in ("", "None", "nan", "-"):
            parts.append(f"{h}: {v}")
    return ". ".join(parts) + "." if parts else ""


def _is_real_data_row(row: List[str]) -> bool:
    """Return True if a row looks like real data (not a header/empty row)."""
    filled = [c for c in row if c and c not in ("None", "nan", "-", "")]
    return len(filled) >= 2


def _to_float(val: str) -> float:
    """Convert a string to float, returning -1.0 on failure."""
    try:
        return float(val.replace(",", "").strip())
    except Exception:
        return -1.0


def _build_summary(data_rows: List[List[str]], header: List[str], sheet_name: str) -> str:
    """Build a natural-language summary for a worksheet."""
    if not data_rows:
        return ""

    header_lower = [h.lower() for h in header]
    count = len(data_rows)

    def col(keywords):
        return next((i for i, h in enumerate(header_lower)
                     if any(k in h for k in keywords)), None)

    status_col   = col(["status"])
    name_col     = col(["equipment name", "name", "description", "check item", "part"])
    id_col       = col(["equipment id", "work order", "part no", "#"])
    site_col     = col(["site", "location"])
    type_col     = col(["maintenance type", "work type", "type"])
    tech_col     = col(["technician", "engineer", "assigned"])
    reorder_col  = col(["reorder"])
    result_col   = col(["result"])
    min_col      = col(["min stock", "minimum"])
    current_col  = col(["current stock", "current"])
    storage_col  = col(["storage", "bin", "location", "shelf"])

    lines = []
    lines.append(
        f"SUMMARY: {sheet_name} contains {count} records. "
        f"Total count: {count}. Number of items: {count}. How many: {count}."
    )

    # ── Status grouping (Equipment Inventory) ─────────────────────────────────
    if status_col is not None:
        groups: dict = defaultdict(list)
        for row in data_rows:
            status = row[status_col] if status_col < len(row) else ""
            if not status:
                continue
            parts = []
            if id_col is not None and id_col < len(row) and row[id_col]:
                parts.append(row[id_col])
            if name_col is not None and name_col < len(row) and row[name_col]:
                parts.append(f"({row[name_col]})")
            groups[status].append(" ".join(parts) or "item")
        for status, items in sorted(groups.items()):
            lines.append(f"Equipment with {status} status: {', '.join(items)}.")

    # ── Inspection results (Inspection Checklist) ─────────────────────────────
    if result_col is not None:
        result_groups: dict = defaultdict(list)
        for row in data_rows:
            result = row[result_col] if result_col < len(row) else ""
            if not result:
                continue
            label = ""
            if id_col is not None and id_col < len(row) and row[id_col]:
                label = row[id_col]
            if name_col is not None and name_col < len(row) and row[name_col]:
                label = f"{label} ({row[name_col]})".strip()
            result_groups[result].append(label or f"row{data_rows.index(row)+2}")
        for result, items in sorted(result_groups.items()):
            lines.append(f"Check items with {result} result: {', '.join(items)}.")

    # ── Maintenance types (Maintenance Log) ───────────────────────────────────
    if type_col is not None and result_col is None:
        types = sorted({row[type_col] for row in data_rows
                        if type_col < len(row) and row[type_col]})
        if types:
            lines.append(f"Maintenance types: {', '.join(types)}.")

    # ── Sites ─────────────────────────────────────────────────────────────────
    if site_col is not None and storage_col != site_col:
        sites = sorted({row[site_col].split("–")[0].strip()
                        for row in data_rows
                        if site_col < len(row) and row[site_col]})
        if sites:
            lines.append(f"Sites covered: {', '.join(sites)}.")

    # ── Technicians ───────────────────────────────────────────────────────────
    if tech_col is not None:
        techs = sorted({row[tech_col] for row in data_rows
                        if tech_col < len(row) and row[tech_col]})
        if techs:
            lines.append(f"Technicians: {', '.join(techs)}.")

    # ── Reorder needed (Spare Parts Inventory) ────────────────────────────────
    # Formula cells return empty with data_only=True.
    # Compute from Min Stock vs Current Stock when Reorder column is empty.
    needs_reorder = []
    for row in data_rows:
        # Method 1: explicit YES in reorder column
        if reorder_col is not None and reorder_col < len(row):
            if row[reorder_col].upper() == "YES":
                parts = []
                if id_col is not None and id_col < len(row):
                    parts.append(row[id_col])
                if name_col is not None and name_col < len(row):
                    parts.append(f"({row[name_col]})")
                needs_reorder.append(" ".join(parts))
                continue

        # Method 2: compute from stock levels (fallback when formula is empty)
        if min_col is not None and current_col is not None:
            min_s = _to_float(row[min_col] if min_col < len(row) else "")
            cur_s = _to_float(row[current_col] if current_col < len(row) else "")
            if min_s >= 0 and cur_s >= 0 and cur_s < min_s:
                parts = []
                if id_col is not None and id_col < len(row):
                    parts.append(row[id_col])
                if name_col is not None and name_col < len(row):
                    parts.append(f"({row[name_col]})")
                needs_reorder.append(" ".join(parts))

    if needs_reorder:
        lines.append(f"Parts needing reorder (current stock below minimum): {', '.join(needs_reorder)}.")

    return "\n".join(lines)


def load_xlsx(path: str) -> List[Dict[str, Any]]:
    """Load an Excel workbook into summary and row-level chunks."""
    start = time.perf_counter()
    path_obj = Path(path).resolve()

    if not path_obj.is_file():
        raise FileNotFoundError(f"Excel file not found: {path}")

    try:
        import openpyxl
    except ImportError as exc:
        raise RuntimeError("openpyxl is required. pip install openpyxl") from exc

    logger.info("Loading Excel workbook", extra={"path": str(path_obj)})

    wb = openpyxl.load_workbook(str(path_obj), data_only=True, read_only=False)
    pages: List[Dict[str, Any]] = []
    page_idx = 0

    for sheet_idx, sheet_name in enumerate(wb.sheetnames, start=1):
        ws = wb[sheet_name]
        all_rows = list(ws.iter_rows(values_only=True))

        if not all_rows:
            continue

        # Find real header row — first row with 3+ filled cells (skips merged titles)
        header_idx = 0
        for i, row in enumerate(all_rows):
            filled = [_cell_str(c) for c in row if _cell_str(c)]
            if len(filled) >= 3:
                header_idx = i
                break

        header = [_cell_str(c) for c in all_rows[header_idx]]
        data_rows = [
            [_cell_str(c) for c in row]
            for row in all_rows[header_idx + 1:]
            if _is_real_data_row([_cell_str(c) for c in row])
        ]

        if not data_rows:
            logger.debug("Skipping empty sheet", extra={"sheet": sheet_name})
            continue

        header_line = " | ".join(header)

        # ── 1. SUMMARY chunk ─────────────────────────────────────────────────
        summary = _build_summary(data_rows, header, sheet_name)
        if summary:
            page_idx += 1
            pages.append({
                "page":        page_idx,
                "text":        f"Sheet: {sheet_name}\n{summary}",
                "source_type": "xlsx",
                "sheet_name":  sheet_name,
            })

        # Identify columns whose values are date formulas (Next Due Date etc.)
        header_lower_list = [h.lower() for h in header]
        last_insp_col = next(
            (i for i, h in enumerate(header_lower_list)
             if "last inspection" in h or "last service" in h or "last checked" in h),
            None,
        )
        next_due_cols = [
            i for i, h in enumerate(header_lower_list)
            if any(k in h for k in ("next due", "next service", "due date"))
        ]

        # ── 2. One chunk per data row ─────────────────────────────────────────
        for row_num, row in enumerate(data_rows, start=header_idx + 2):
            if not any(row):
                continue

            # Fill empty Next Due Date cells via computation
            if last_insp_col is not None and last_insp_col < len(row):
                base_date_str = row[last_insp_col]
                for nd_col in next_due_cols:
                    if nd_col < len(row) and not row[nd_col]:
                        row[nd_col] = _compute_next_due(base_date_str)

            pipe_line = " | ".join(row)
            nl_line   = _make_nl_row(header, row)

            page_idx += 1
            pages.append({
                "page":        page_idx,
                "text":        (
                    f"Sheet: {sheet_name} | Row {row_num}\n"
                    f"{header_line}\n"
                    f"{pipe_line}\n"
                    f"{nl_line}"
                ),
                "source_type": "xlsx",
                "sheet_name":  sheet_name,
            })

        logger.debug(
            "Extracted sheet",
            extra={"sheet": sheet_name, "data_rows": len(data_rows)},
        )

    wb.close()

    duration = round(time.perf_counter() - start, 2)
    logger.info(
        "Excel workbook loaded",
        extra={"total_chunks": len(pages), "time_s": duration},
    )

    if not pages:
        raise ValueError(f"Excel file '{path_obj.name}' contains no extractable data.")

    return pages
