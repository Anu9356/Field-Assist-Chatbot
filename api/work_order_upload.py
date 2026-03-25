# In your routes file — e.g. api/routes/admin.py
from fastapi import APIRouter, UploadFile, File, Depends
import shutil, tempfile, os
from metadata.field_assist_seed import seed_from_excel

router = APIRouter(prefix="/admin", tags=["admin"])

@router.post("/seed-field-assist")
async def seed_field_assist(file: UploadFile = File(...)):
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