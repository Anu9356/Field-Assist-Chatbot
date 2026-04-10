from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer
from auth.jwt_handler import verify_token

security = HTTPBearer()

def get_current_user(token=Depends(security)):
    """Return the authenticated user payload from the bearer token."""
    try:
        payload = verify_token(token.credentials)
        return payload
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")

def require_admin(user=Depends(get_current_user)):
    """Guard dependency that restricts access to admins."""
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user
