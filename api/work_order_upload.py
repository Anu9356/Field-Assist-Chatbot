# In your routes file — e.g. api/routes/admin.py
from fastapi import APIRouter, UploadFile, File, Depends, HTTPException, Body
from typing import Dict, Any, List
import shutil, tempfile, os, datetime
from psycopg2.extras import RealDictCursor
from metadata.db import _conn
from metadata.field_assist_seed import seed_from_excel

router = APIRouter(prefix="/admin", tags=["admin"])

ALLOWED_TABLES = {
    "locations": {"table": "locations", "pk": ["location_id"]},
    "equipment": {"table": "equipment_assets", "pk": ["equipment_id"]},
    "procedure_templates": {"table": "procedure_templates", "pk": ["procedure_id"]},
    "procedure_steps": {"table": "procedure_steps", "pk": ["procedure_id", "step_number"]},
    "procedure_tools": {"table": "procedure_tools", "pk": ["procedure_id", "tool_name"]},
    "procedure_ppe": {"table": "procedure_ppe", "pk": ["procedure_id", "ppe_item"]},
    "inventory": {"table": "inventory", "pk": ["item_id"]},
    "procedure_materials": {"table": "procedure_materials", "pk": ["procedure_id", "item_id"]},
    "work_orders": {"table": "work_orders", "pk": ["work_order_id"]},
    "users": {"table": "users", "pk": ["id"]},
}

@router.get("/table/{domain}")
async def get_table_data(domain: str):
    """Fetch up to 500 rows from an allowed admin data table."""
    if domain not in ALLOWED_TABLES:
        raise HTTPException(status_code=400, detail="Invalid domain")
        
    table_name = ALLOWED_TABLES[domain]["table"]
    
    with _conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(f"SELECT * FROM {table_name} LIMIT 500")
            rows = cur.fetchall()
            
    def _serialize(val):
        """Serialize datetime values for JSON responses."""
        if isinstance(val, (datetime.date, datetime.datetime)):
            return val.isoformat()
        return val
        
    results = [{k: _serialize(v) for k, v in r.items()} for r in rows]
    return {"results": results}

@router.post("/table/{domain}")
async def upsert_table_data(domain: str, payload: Dict[str, Any] = Body(...)):
    """Insert or update a row in an allowed admin data table."""
    if domain not in ALLOWED_TABLES:
        raise HTTPException(status_code=400, detail="Invalid domain")
        
    table_info = ALLOWED_TABLES[domain]
    table_name = table_info["table"]
    pk = table_info["pk"]
        
    if domain == "users" and (payload.get("id") is None or str(payload.get("id")).strip() == ""):
        payload.pop("id", None)
        pk = []

    for p in pk:
        if payload.get(p) is None or str(payload.get(p)).strip() == "":
            raise HTTPException(status_code=400, detail=f"Missing primary key field: {p}")
            
    if domain == "users":
        user_id = payload.get("id")
        is_new_user = False
        if not user_id:
            is_new_user = True
        else:
            with _conn() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1 FROM users WHERE id = %s", (user_id,))
                    if not cur.fetchone():
                        is_new_user = True
                        
        if is_new_user:
            if "name" in payload and "password_hash" not in payload:
                from auth.password import hash_password
                name = str(payload["name"])
                default_pw = f"{name.capitalize()}@123"
                payload["password_hash"] = hash_password(default_pw)
            
            if "created_at" not in payload:
                from datetime import datetime
                payload["created_at"] = datetime.utcnow().isoformat()

        if False:
            raise HTTPException(status_code=400, detail=f"Missing primary key field: {p}")
            
    # Clean payload to avoid SQL injection on columns or un-mapped fields
    # Only alphanumeric and underscores allowed for keys
    columns = [c for c in payload.keys() if str(c).replace('_', '').isalnum()]
    if not columns:
        raise HTTPException(status_code=400, detail="No valid columns provided")
        
    values = [payload[c] for c in columns]
    
    cols_str = ", ".join([f'"{c}"' for c in columns])
    placeholders = ", ".join(["%s"] * len(columns))
    
    updates = []
    for c in columns:
        if c not in pk and c != 'created_at':
            updates.append(f'"{c}" = EXCLUDED."{c}"')
            
    update_str = ", ".join(updates) if updates else "updated_at = NOW()" if 'updated_at' in [c.lower() for c in columns] else None
    pk_str = ", ".join([f'"{p}"' for p in pk])
    
    if update_str:
        conflict_action = f"DO UPDATE SET {update_str}"
    else:
        conflict_action = "DO NOTHING"
    
    if pk_str:
        sql = f"INSERT INTO {table_name} ({cols_str}) VALUES ({placeholders}) ON CONFLICT ({pk_str}) {conflict_action}"
    else:
        sql = f"INSERT INTO {table_name} ({cols_str}) VALUES ({placeholders})"
    
    try:
        with _conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, tuple(values))
        return {"status": "success"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/seed-field-assist")
async def seed_field_assist(file: UploadFile = File(...)):
    """Seed field-assist data from an uploaded Excel file."""
    # Save uploaded file to temp location
    with tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx") as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = tmp.name

    try:
        result = seed_from_excel(tmp_path)
        return {
            "status": "success",
            "counts": result["counts"],
            "warnings": result["warnings"]
        }
    finally:
        os.unlink(tmp_path)  # clean up temp file
