"""
metadata/field_assist_seed.py

Reads field_assist_v2.xlsx and upserts all data into the Field Assist tables.
Tables must already exist (created by init_field_assist_schema() at startup).

All FK lookups use LOWER() for case-insensitive matching —
no casing issues between Excel data and DB values.
"""

import math
from api.logger import get_logger
from .db import _conn

logger = get_logger("metadata.field_assist_seed")

_WORK_TYPE_MAP = {
    "Maintenance": "MAINT",
    "Inspection":  "INSP",
    "Testing":     "TEST",
    "Repair":      "REPR",
    "Emergency":   "EMRG",
}


def _v(val):
    """Convert NaN / NaT / None to Python None. Return everything else as-is."""
    if val is None:
        return None
    try:
        if math.isnan(float(val)):
            return None
    except (TypeError, ValueError):
        pass
    return val


def _str(val):
    """Safe string — strips whitespace, returns None if empty."""
    v = _v(val)
    if v is None:
        return None
    s = str(v).strip()
    return s if s else None


def _sheet(xl: dict, *names: str):
    """Return first matching DataFrame, trying each name in order."""
    for name in names:
        if name in xl:
            return xl[name]
    return None


def _resolve_location_id(cur, name: str, context: str, warnings: list):
    """Resolve location name -> location_id using case-insensitive match."""
    if not name:
        return None
    cur.execute(
        "SELECT location_id FROM locations WHERE LOWER(name) = LOWER(%s) LIMIT 1",
        (name,)
    )
    row = cur.fetchone()
    if row:
        return row[0]
    msg = f"{context}: location name '{name}' not found in locations table"
    warnings.append(msg)
    logger.warning(msg)
    return None


def _resolve_equipment_id(cur, name: str, context: str, warnings: list):
    """Resolve equipment name -> equipment_id using case-insensitive match."""
    if not name:
        return None
    cur.execute(
        "SELECT equipment_id FROM equipment_assets WHERE LOWER(equipment_name) = LOWER(%s) LIMIT 1",
        (name,)
    )
    row = cur.fetchone()
    if row:
        return row[0]
    msg = f"{context}: equipment name '{name}' not found in equipment_assets table"
    warnings.append(msg)
    logger.warning(msg)
    return None


def _resolve_procedure_id(cur, title: str, context: str, warnings: list):
    """Resolve procedure title -> procedure_id using case-insensitive match."""
    if not title:
        return None
    cur.execute(
        "SELECT procedure_id FROM procedure_templates WHERE LOWER(title) = LOWER(%s) LIMIT 1",
        (title,)
    )
    row = cur.fetchone()
    if row:
        return row[0]
    msg = f"{context}: procedure title '{title}' not found in procedure_templates table"
    warnings.append(msg)
    logger.warning(msg)
    return None


def _resolve_item_id(cur, item_id: str, context: str, warnings: list):
    """Verify item_id exists in inventory using case-insensitive match."""
    if not item_id:
        return None
    cur.execute(
        "SELECT item_id FROM inventory WHERE LOWER(item_id) = LOWER(%s) LIMIT 1",
        (item_id,)
    )
    row = cur.fetchone()
    if row:
        return row[0]
    msg = f"{context}: item_id '{item_id}' not found in inventory table"
    warnings.append(msg)
    logger.warning(msg)
    return None


def seed_from_excel(filepath: str) -> dict:
    """
    Load all sheets from the Excel workbook and upsert into the database.
    Every insert uses ON CONFLICT DO UPDATE - safe to re-run.

    Returns:
        dict with keys: counts (rows upserted per table), warnings (list of strings)
    """
    import pandas as pd

    xl       = pd.read_excel(filepath, sheet_name=None)
    counts   = {}
    warnings = []

    with _conn() as conn:
        with conn.cursor() as cur:

            # 1. Locations
            df = _sheet(xl, "📍 Locations", "Locations")
            n  = 0
            if df is not None:
                for _, r in df.iterrows():
                    cur.execute("""
                        INSERT INTO locations (location_id, name, address, region)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (location_id) DO UPDATE
                            SET name    = EXCLUDED.name,
                                address = EXCLUDED.address,
                                region  = EXCLUDED.region
                    """, (_str(r.get("Location ID")), _str(r.get("Name")),
                          _str(r.get("Address")),     _str(r.get("Region"))))
                    n += 1
            counts["locations"] = n
            logger.info(f"locations: {n} rows upserted")

            # 2. Equipment assets
            # The Equipment sheet uses "Location ID" column which contains
            # the actual ID (ABCDE, KLMNO) not the name - use directly
            df = _sheet(xl, "⚙️ Equipment", "Equipment")
            n  = 0
            if df is not None:
                for _, r in df.iterrows():
                    loc_id = _str(r.get("Location ID"))

                    install = _v(r.get("Install Date"))
                    if install is not None:
                        try:
                            install = install.date() if hasattr(install, "date") else install
                        except Exception:
                            install = None

                    cur.execute("""
                        INSERT INTO equipment_assets
                            (equipment_id, equipment_name, equipment_type,
                             manufacturer, model, voltage_rating,
                             location_id, install_date)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (equipment_id) DO UPDATE
                            SET equipment_name = EXCLUDED.equipment_name,
                                equipment_type = EXCLUDED.equipment_type,
                                manufacturer   = EXCLUDED.manufacturer,
                                model          = EXCLUDED.model,
                                voltage_rating = EXCLUDED.voltage_rating,
                                location_id    = EXCLUDED.location_id,
                                install_date   = EXCLUDED.install_date
                    """, (_str(r.get("Equipment ID")), _str(r.get("Name")),
                          _str(r.get("Type")),          _str(r.get("Manufacturer")),
                          _str(r.get("Model")),         _str(r.get("Voltage Rating")),
                          loc_id,                       install))
                    n += 1
            counts["equipment_assets"] = n
            logger.info(f"equipment_assets: {n} rows upserted")

            # 3. Procedure templates
            # "Applies To Location" column contains location NAME not ID
            # Resolve to location_id. NULL = applies to all sites.
            df = _sheet(xl, "📐 Procedure Templates", "Procedure Templates")
            n  = 0
            if df is not None:
                for _, r in df.iterrows():
                    raw_wt  = _str(r.get("Work Type")) or ""
                    wt_code = _WORK_TYPE_MAP.get(raw_wt, raw_wt[:5].upper())

                    raw_loc = _str(r.get("Applies To Location"))
                    loc_id  = None
                    if raw_loc and "all sites" not in raw_loc.lower():
                        loc_id = _resolve_location_id(
                            cur, raw_loc,
                            f"procedure template '{r.get('Procedure ID')}'",
                            warnings
                        )

                    cur.execute("""
                        INSERT INTO procedure_templates
                            (procedure_id, title, work_type, equipment_type,
                             applies_to_location_id, version, description)
                        VALUES (%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (procedure_id) DO UPDATE
                            SET title                  = EXCLUDED.title,
                                work_type              = EXCLUDED.work_type,
                                equipment_type         = EXCLUDED.equipment_type,
                                applies_to_location_id = EXCLUDED.applies_to_location_id,
                                version                = EXCLUDED.version,
                                description            = EXCLUDED.description,
                                updated_at             = NOW()
                    """, (_str(r.get("Procedure ID")), _str(r.get("Title")),
                          wt_code,                     _str(r.get("Equipment Type")),
                          loc_id,                      int(_v(r.get("Version")) or 1),
                          _str(r.get("Description"))))
                    n += 1
            counts["procedure_templates"] = n
            logger.info(f"procedure_templates: {n} rows upserted")

            # 4. Procedure steps
            df = _sheet(xl, "📝 Procedure Steps", "Procedure Steps")
            n  = 0
            if df is not None:
                for _, r in df.iterrows():
                    proc_id = _str(r.get("Procedure ID"))
                    if not proc_id:
                        continue
                    cur.execute("""
                        INSERT INTO procedure_steps
                            (procedure_id, step_number, step_desc, acceptance_criteria)
                        VALUES (%s,%s,%s,%s)
                        ON CONFLICT (procedure_id, step_number) DO UPDATE
                            SET step_desc           = EXCLUDED.step_desc,
                                acceptance_criteria = EXCLUDED.acceptance_criteria
                    """, (proc_id,
                          int(_v(r.get("Step #")) or 0),
                          _str(r.get("Step Description")),
                          _str(r.get("Acceptance Criteria"))))
                    n += 1
            counts["procedure_steps"] = n
            logger.info(f"procedure_steps: {n} rows upserted")

            # 5. Procedure tools
            df = _sheet(xl, "🔧 Procedure Tools", "Procedure Tools")
            n  = 0
            if df is not None:
                for _, r in df.iterrows():
                    proc_id = _str(r.get("Procedure ID"))
                    if not proc_id:
                        continue
                    cur.execute("""
                        INSERT INTO procedure_tools (procedure_id, tool_name, quantity)
                        VALUES (%s,%s,%s)
                        ON CONFLICT DO NOTHING
                    """, (proc_id,
                          _str(r.get("Tool / Equipment")),
                          int(_v(r.get("Qty")) or 1)))
                    n += 1
            counts["procedure_tools"] = n
            logger.info(f"procedure_tools: {n} rows upserted")

            # 6. Procedure PPE
            df = _sheet(xl, "🦺 Procedure PPE", "Procedure PPE")
            n  = 0
            if df is not None:
                for _, r in df.iterrows():
                    proc_id = _str(r.get("Procedure ID"))
                    if not proc_id:
                        continue
                    cur.execute("""
                        INSERT INTO procedure_ppe (procedure_id, ppe_item)
                        VALUES (%s,%s)
                        ON CONFLICT DO NOTHING
                    """, (proc_id, _str(r.get("PPE Item"))))
                    n += 1
            counts["procedure_ppe"] = n
            logger.info(f"procedure_ppe: {n} rows upserted")

            # 7. Inventory
            df = _sheet(xl, "📦 Inventory", "Inventory")
            n  = 0
            if df is not None:
                for _, r in df.iterrows():
                    item_id = _str(r.get("Item ID"))
                    if not item_id:
                        continue
                    cur.execute("""
                        INSERT INTO inventory
                            (item_id, item_name, category, unit,
                             qty_in_stock, min_stock_level,
                             warehouse_location, bin_number,
                             supplier, unit_cost_aud)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (item_id) DO UPDATE
                            SET item_name          = EXCLUDED.item_name,
                                category           = EXCLUDED.category,
                                unit               = EXCLUDED.unit,
                                qty_in_stock       = EXCLUDED.qty_in_stock,
                                min_stock_level    = EXCLUDED.min_stock_level,
                                warehouse_location = EXCLUDED.warehouse_location,
                                bin_number         = EXCLUDED.bin_number,
                                supplier           = EXCLUDED.supplier,
                                unit_cost_aud      = EXCLUDED.unit_cost_aud,
                                updated_at         = NOW()
                    """, (item_id,                    _str(r.get("Item Name")),
                          _str(r.get("Category")),    _str(r.get("Unit")),
                          int(  _v(r.get("Qty In Stock"))    or 0),
                          int(  _v(r.get("Min Stock Level")) or 0),
                          _str(r.get("Warehouse")),   _str(r.get("Bin")),
                          _str(r.get("Supplier")),
                          float(_v(r.get("Unit Cost (AUD)")) or 0)))
                    n += 1
            counts["inventory"] = n
            logger.info(f"inventory: {n} rows upserted")

            # 8. Procedure materials
            df = _sheet(xl, "🧰 Procedure Materials", "Procedure Materials")
            n  = 0
            if df is not None:
                for _, r in df.iterrows():
                    proc_id = _str(r.get("Procedure ID"))
                    item_id = _str(r.get("Item ID"))
                    if not proc_id or not item_id:
                        continue

                    verified_item_id = _resolve_item_id(
                        cur, item_id,
                        f"procedure_materials proc='{proc_id}'",
                        warnings
                    )
                    if not verified_item_id:
                        continue

                    cur.execute("""
                        INSERT INTO procedure_materials
                            (procedure_id, item_id, qty_required, notes)
                        VALUES (%s,%s,%s,%s)
                        ON CONFLICT (procedure_id, item_id) DO UPDATE
                            SET qty_required = EXCLUDED.qty_required,
                                notes        = EXCLUDED.notes
                    """, (proc_id, verified_item_id,
                          int(_v(r.get("Qty Required")) or 1),
                          _str(r.get("Notes"))))
                    n += 1
            counts["procedure_materials"] = n
            logger.info(f"procedure_materials: {n} rows upserted")

            # 9. Work orders
            # Sheet stores location NAME, equipment NAME, procedure TITLE
            # All resolved to IDs via case-insensitive lookup before inserting
            df = _sheet(xl, "📋 Work Orders", "Work Orders")
            n  = 0
            if df is not None:
                for _, r in df.iterrows():
                    wo_id = _str(r.get("WO ID"))
                    if not wo_id:
                        continue

                    raw_wt  = _str(r.get("Work Type")) or ""
                    wt_code = _WORK_TYPE_MAP.get(raw_wt, raw_wt[:5].upper())

                    sched = _v(r.get("Scheduled"))
                    if sched is not None:
                        try:
                            sched = sched.date() if hasattr(sched, "date") else sched
                        except Exception:
                            sched = None

                    proc_id = _resolve_procedure_id(
                        cur, _str(r.get("Procedure Template")),
                        f"WO '{wo_id}'", warnings
                    )
                    if not proc_id:
                        continue

                    equip_id = _resolve_equipment_id(
                        cur, _str(r.get("Equipment")),
                        f"WO '{wo_id}'", warnings
                    )
                    if not equip_id:
                        continue

                    loc_id = _resolve_location_id(
                        cur, _str(r.get("Location")),
                        f"WO '{wo_id}'", warnings
                    )
                    if not loc_id:
                        continue

                    cur.execute("""
                        INSERT INTO work_orders
                            (work_order_id, title, work_type, status, priority,
                             location_id, equipment_id, procedure_id,
                             scheduled_date, estimated_hrs, special_notes)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (work_order_id) DO UPDATE
                            SET title          = EXCLUDED.title,
                                work_type      = EXCLUDED.work_type,
                                status         = EXCLUDED.status,
                                priority       = EXCLUDED.priority,
                                location_id    = EXCLUDED.location_id,
                                equipment_id   = EXCLUDED.equipment_id,
                                procedure_id   = EXCLUDED.procedure_id,
                                scheduled_date = EXCLUDED.scheduled_date,
                                estimated_hrs  = EXCLUDED.estimated_hrs,
                                special_notes  = EXCLUDED.special_notes,
                                updated_at     = NOW()
                    """, (wo_id,                          _str(r.get("Title")),
                          wt_code,                        _str(r.get("Status"))  or "Open",
                          _str(r.get("Priority"))         or "Normal",
                          loc_id,                         equip_id,
                          proc_id,                        sched,
                          float(_v(r.get("Est. Hrs"))     or 0),
                          _str(r.get("Special Notes"))))
                    n += 1
            counts["work_orders"] = n
            logger.info(f"work_orders: {n} rows upserted")

        conn.commit()

    logger.info(f"seed_from_excel complete — counts: {counts}")
    return {"counts": counts, "warnings": warnings}