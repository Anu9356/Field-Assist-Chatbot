from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer
from auth.jwt_handler import verify_token

security = HTTPBearer()

def get_current_user(token=Depends(security)):
    try:
        payload = verify_token(token.credentials)
        return payload
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")