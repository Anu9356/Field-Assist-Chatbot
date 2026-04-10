import uuid
from fastapi import APIRouter, HTTPException
from auth.auth_models import RegisterRequest, LoginRequest, TokenResponse
from auth.password import hash_password, verify_password
from auth.jwt_handler import create_access_token
from metadata.postgres_client import (
    create_user,
    get_user_by_email,
    get_user_by_id
)

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post("/register", response_model=TokenResponse)
def register(req: RegisterRequest):
    """Register a new user and return an access token."""
    existing = get_user_by_email(req.email)
    if existing:
        raise HTTPException(status_code=400, detail="User already exists")

    password_hash = hash_password(req.password)
    user_id = create_user(req.name, req.email, password_hash, req.role)

    token = create_access_token({
        "user_id": user_id,
        "email": req.email,
        "role": req.role,
        "name": req.name
    })

    return {"access_token": token, "role": req.role, "name": req.name, "email": req.email}


@router.post("/login", response_model=TokenResponse)
def login(req: LoginRequest):
    """Authenticate a user and return an access token."""
    user = get_user_by_email(req.email)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    user_id, name, email, password_hash, role = user

    if not verify_password(req.password, password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    token = create_access_token({
        "user_id": user_id,
        "email": email,
        "role": role,
        "name": name
    })

    return {"access_token": token, "role": role, "name": name, "email": email}


@router.post("/guest", response_model=TokenResponse)
def guest_login():
    """Create a guest identity and return a guest access token."""
    guest_id = str(uuid.uuid4())
    guest_name = "Guest User"
    
    token = create_access_token({
        "user_id": guest_id,
        "email": None,
        "role": "guest",
        "name": guest_name
    })
    
    return {"access_token": token, "role": "guest", "name": guest_name, "email": None}
