import os
import bcrypt
from datetime import datetime, timedelta, timezone
from typing import Optional

from jose import JWTError, jwt
from fastapi import HTTPException, status, Depends
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel

from app.database import get_connection

SECRET_KEY = os.getenv("AGENTFLOW_SECRET_KEY")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("AGENTFLOW_ACCESS_TOKEN_EXPIRE_MINUTES", "4320"))  # 3 days

if not SECRET_KEY:
    raise RuntimeError("AGENTFLOW_SECRET_KEY environment variable is not set")

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/employees/login", auto_error=False)


class Employee(BaseModel):
    id: int
    email: str
    name: str
    role: str
    is_active: bool


class Token(BaseModel):
    access_token: str
    token_type: str


class EmployeeCreate(BaseModel):
    email: str
    password: str
    role: str


class EmployeeLogin(BaseModel):
    email: str
    password: str


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a bcrypt hash."""
    return bcrypt.checkpw(
        plain_password.encode("utf-8"), hashed_password.encode("utf-8")
    )


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Create a signed JWT access token."""
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict:
    """Decode and validate a JWT access token."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )


def get_employee_by_email(email: str):
    connection = get_connection()
    try:
        return connection.execute(
            "SELECT id, email, password_hash, role, is_active, created_at, last_login FROM employees WHERE email = ?",
            (email,),
        ).fetchone()
    finally:
        connection.close()


def authenticate_employee(email: str, password: str):
    """Authenticate an employee by email and password. Returns Employee dict or None."""
    row = get_employee_by_email(email)
    if not row:
        return None
    if not verify_password(password, row["password_hash"]):
        return None
    if not row["is_active"]:
        return None
    return {
        "id": row["id"],
        "email": row["email"],
        "role": row["role"],
        "is_active": bool(row["is_active"]),
    }


def get_current_employee(token: str = Depends(oauth2_scheme)) -> Employee:
    """Dependency: get the current authenticated employee from the JWT bearer token."""
    if token is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_access_token(token)
    email: str = payload.get("sub")
    if email is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    row = get_employee_by_email(email)
    if not row or not row["is_active"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Employee not found or inactive.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return Employee(
        id=row["id"],
        email=row["email"],
        name=row["name"] if "name" in row.keys() else row["email"],
        role=row["role"],
        is_active=bool(row["is_active"]),
    )


def get_current_employee_optional(
    token: Optional[str] = Depends(oauth2_scheme),
) -> Optional[Employee]:
    """Dependency: get the current employee if authenticated, else None."""
    if token is None:
        return None
    try:
        return get_current_employee(token)
    except HTTPException:
        return None


def require_role(allowed_roles: list[str]):
    """Dependency factory: require the current employee to have one of the allowed roles."""

    def role_checker(current_employee: Employee = Depends(get_current_employee)) -> Employee:
        if current_employee.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient permissions. Required roles: {', '.join(allowed_roles)}.",
            )
        return current_employee

    return role_checker


SUPER_ADMIN_ROLES = ["Super Admin"]
KYC_ADMIN_ROLES = ["Super Admin", "KYC Admin"]
BD_EXECUTIVE_ROLES = ["Super Admin", "BD Executive"]
ALL_EMPLOYEE_ROLES = ["Super Admin", "KYC Admin", "BD Executive"]
