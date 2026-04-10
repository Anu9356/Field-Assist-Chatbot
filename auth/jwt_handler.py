import os
from datetime import datetime, timedelta
from jose import jwt

SECRET = os.getenv("JWT_SECRET", "change-me")
ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "60"))

def create_access_token(data: dict):
    """Create a signed JWT for the provided payload."""
    to_encode = data.copy()

    expire = datetime.utcnow() + timedelta(minutes=EXPIRE_MINUTES)
    to_encode.update({"exp": expire})

    token = jwt.encode(to_encode, SECRET, algorithm=ALGORITHM)
    return token


def verify_token(token: str):
    """Verify and decode a JWT."""
    return jwt.decode(token, SECRET, algorithms=[ALGORITHM])
