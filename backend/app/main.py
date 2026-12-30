from fastapi import (
    FastAPI,
    HTTPException,
    UploadFile,
    File,
    Form,
    Depends,
    status
)
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr
from pathlib import Path
from typing import Literal, List, Optional
import secrets
import hashlib
import traceback
import os
import uuid
import re
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv



from app.database import init_db, get_connection
from app.email import (
    send_invitation_email,
    send_kyc_submission_email,
    send_resubmission_email,
    send_decision_email,
)
from app.auth import (
    authenticate_employee,
    create_access_token,
    get_current_employee,
    get_current_employee_optional,
    require_role,
    Employee,
    EmployeeLogin,
    EmployeeCreate,
    hash_password,
    SUPER_ADMIN_ROLES,
    KYC_ADMIN_ROLES,
    BD_EXECUTIVE_ROLES,
    ALL_EMPLOYEE_ROLES,
)


# ==========================================
# APPLICATION CONFIGURATION
# ==========================================

# Test-only capture storage
_test_captured_invitations = {}

app = FastAPI(
    title="AgentFlow",
    description="Travel Agent KYC Automation Platform",
    version="1.0.0"
)

@app.get("/api/test/captured-invitation/{member_id}")
def get_captured_invitation(member_id: str):
    if os.getenv("AGENTFLOW_TEST_MODE") != "1":
        raise HTTPException(status_code=404, detail="Not found")
    inv = _test_captured_invitations.get(member_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Captured invitation not found")
    return inv


ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("ALLOWED_ORIGINS", "http://127.0.0.1:5500").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "Origin"],
    expose_headers=["Content-Disposition"],
)


@app.middleware("http")
async def security_headers(request, call_next):
    response: Response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Cache-Control"] = "no-store"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "frame-ancestors 'none';"
    )
    return response


# ==========================================
# RATE LIMITING (simple in-memory)
# ==========================================

import time

_RATE_LIMIT_WINDOW_SECONDS = 60
_RATE_LIMIT_MAX_REQUESTS = 60
_rate_limit_records: dict[str, list[float]] = {}


def _client_identifier(request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@app.middleware("http")
async def rate_limit(request, call_next):
    if request.url.path.startswith("/static"):
        return await call_next(request)

    now = time.time()
    client = _client_identifier(request)
    window_start = now - _RATE_LIMIT_WINDOW_SECONDS
    records = _rate_limit_records.get(client, [])
    records = [ts for ts in records if ts > window_start]

    if len(records) >= _RATE_LIMIT_MAX_REQUESTS:
        return Response(
            content="Too many requests. Please slow down.",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            media_type="text/plain",
        )

    records.append(now)
    _rate_limit_records[client] = records

    return await call_next(request)

BASE_DIR = Path(__file__).resolve().parents[2]
FRONTEND_DIR = BASE_DIR / "frontend"

# Document storage is kept OUTSIDE any publicly served directory.
# Only /static (the frontend) is mounted; this storage dir is never mounted.
STORAGE_DIR = Path(
    os.getenv("AGENTFLOW_STORAGE_DIR", Path.home() / "agentflow_storage")
)
STORAGE_DIR.mkdir(parents=True, exist_ok=True)
# Legacy storage location (pre-hardening). Kept for reading existing uploads.
LEGACY_STORAGE_DIR = BASE_DIR / "storage"

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

ID_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
CERTIFICATE_EXTENSIONS = {".pdf"}

APP_BASE_URL = os.getenv("APP_BASE_URL", "http://127.0.0.1:8000")
KYC_TEAM_EMAIL = os.getenv("KYC_TEAM_EMAIL", "kyc@agentflow.local")


app.mount(
    "/static",
    StaticFiles(directory=FRONTEND_DIR),
    name="static"
)

# ==========================================
# DEVELOPMENT-ONLY HELPERS
# ==========================================

def _is_development() -> bool:
    return os.getenv("APP_ENV", "development").strip().lower() == "development"


DUMMY_MEMBER_ID = "DEV0001"
DUMMY_SUBMISSION = {
    "owner_name": "Dev Demo Agent",
    "email": "dev.demo@example.com",
    "phone": "+91-90000-00000",
    "business_type": "Sole Proprietorship",
    "business_name": "Dev Demo Travel Agency",
    "registered_address": "123 Dev Street, Demo City, State 110001",
}

DUMMY_DOCUMENTS = [
    ("pan_card", "PAN Card", ".pdf"),
    ("aadhaar_card", "Aadhaar Card", ".pdf"),
    ("gst_certificate", "GST Certificate", ".pdf"),
    ("bank_passbook", "Bank Passbook", ".pdf"),
    ("cancelled_cheque", "Cancelled Cheque", ".pdf"),
]


@app.post("/api/dev/create-dummy-kyc")
def create_dummy_kyc():
    """Create a complete dummy KYC submission (development only).

    Creates an invitation, agent submission, document records and a set of
    placeholder document files so a KYC reviewer can exercise the full review
    flow without a real agent uploading anything.
    """
    if not _is_development():
        raise HTTPException(
            status_code=403,
            detail="Dummy KYC creation is only available in development mode.",
        )

    connection = get_connection()

    try:
        # Idempotent: reuse existing dummy member if present.
        existing = connection.execute(
            "SELECT member_id FROM invitations WHERE member_id = ?",
            (DUMMY_MEMBER_ID,),
        ).fetchone()

        if existing is None:
            token = secrets.token_urlsafe(32)
            token_hash = hashlib.sha256(token.encode()).hexdigest()

            connection.execute(
                """
                INSERT INTO invitations (
                    member_id,
                    token_hash,
                    token,
                    status
                )
                VALUES (?, ?, ?, 'Agent Registered')
                """,
                (DUMMY_MEMBER_ID, token_hash, token),
            )

        # Upsert the agent submission.
        connection.execute(
            """
            INSERT INTO agent_submissions (
                member_id,
                owner_name,
                email,
                phone,
                business_type,
                business_name,
                registered_address,
                gst_registered,
                gst_number
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'no', NULL)
            ON CONFLICT(member_id) DO UPDATE SET
                owner_name = excluded.owner_name,
                email = excluded.email,
                phone = excluded.phone,
                business_type = excluded.business_type,
                business_name = excluded.business_name,
                registered_address = excluded.registered_address
            """,
            (
                DUMMY_MEMBER_ID,
                DUMMY_SUBMISSION["owner_name"],
                DUMMY_SUBMISSION["email"],
                DUMMY_SUBMISSION["phone"],
                DUMMY_SUBMISSION["business_type"],
                DUMMY_SUBMISSION["business_name"],
                DUMMY_SUBMISSION["registered_address"],
            ),
        )

        member_folder = STORAGE_DIR / DUMMY_MEMBER_ID
        member_folder.mkdir(parents=True, exist_ok=True)

        document_types = [doc[0] for doc in DUMMY_DOCUMENTS]

        for document_type, original_name, extension in DUMMY_DOCUMENTS:
            # Ensure a document row exists.
            existing_doc = connection.execute(
                "SELECT id FROM documents WHERE member_id = ? AND document_type = ?",
                (DUMMY_MEMBER_ID, document_type),
            ).fetchone()

            if existing_doc is None:
                connection.execute(
                    """
                    INSERT INTO documents (
                        member_id,
                        document_type,
                        original_filename,
                        stored_filename,
                        file_path,
                        file_size,
                        uploaded_at,
                        verification_status
                    )
                    VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, 'Not Reviewed')
                    """,
                    (
                        DUMMY_MEMBER_ID,
                        document_type,
                        f"{original_name}{extension}",
                        f"{document_type}{extension}",
                        str(member_folder / f"{document_type}{extension}"),
                        0,
                    ),
                )

            # Write a tiny placeholder file so downloads work.
            storage_path = member_folder / f"{document_type}{extension}"
            if not storage_path.exists():
                storage_path.write_bytes(b"%PDF-1.4 dummy placeholder\n")

        connection.commit()

        return {
            "success": True,
            "message": "Dummy KYC created.",
            "member_id": DUMMY_MEMBER_ID,
            "document_types": document_types,
        }

    except HTTPException:
        connection.rollback()
        raise

    except Exception:
        connection.rollback()
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail="Unable to create dummy KYC."
        )

    finally:
        connection.close()


# ==========================================
# DATABASE INITIALIZATION
# ==========================================

@app.on_event("startup")
def startup():
    init_db()
    print("AgentFlow database initialized successfully.")


# ==========================================
# DATA MODELS
# ==========================================

class InvitationCreate(BaseModel):
    member_id: Optional[str] = None
    agent_email: Optional[str] = None
    agent_name: Optional[str] = None
    send_email: bool = False


class AgentSubmission(BaseModel):
    token: str
    owner_name: str
    email: EmailStr
    phone: str

    business_type: Literal[
        "Freelancer",
        "Sole Proprietorship",
        "Partnership",
        "Company"
    ]

    business_name: str
    registered_address: str


# ==========================================
# BASIC ROUTES
# ==========================================

@app.get("/")
def home():
    return {
        "application": "AgentFlow",
        "message": "Travel Agent KYC Automation System",
        "status": "Running"
    }


@app.get("/admin")
def admin_dashboard():
    response = FileResponse(
        FRONTEND_DIR / "admin" / "index.html"
    )
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, proxy-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


@app.get("/agent/")
def agent_portal():
    return FileResponse(
        FRONTEND_DIR / "agent" / "index.html"
    )


@app.get("/api/health")
def health():
    return {"ok": True}


# ==========================================
# EMPLOYEE AUTHENTICATION
# ==========================================

@app.post("/api/employees/login", response_model=dict)
def employee_login(login: EmployeeLogin):
    """Authenticate an employee and return a JWT access token."""
    employee = authenticate_employee(login.email, login.password)
    if not employee:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Update last login
    connection = get_connection()
    try:
        connection.execute(
            "UPDATE employees SET last_login = CURRENT_TIMESTAMP WHERE id = ?",
            (employee["id"],),
        )
        connection.commit()
    finally:
        connection.close()

    access_token = create_access_token(
        data={"sub": employee["email"], "role": employee["role"]}
    )

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "employee": {
            "id": employee["id"],
            "email": employee["email"],
            "role": employee["role"],
        },
    }


@app.post("/api/employees/init-super-admin")
def init_super_admin(
    employee: EmployeeCreate,
    current_employee: Optional[Employee] = Depends(get_current_employee_optional),
):
    """Initialize a Super Admin account.

    Bootstrap: if no employees exist yet, the call is allowed unauthenticated.
    Once at least one employee exists, only an existing Super Admin may create
    another Super Admin.
    """
    connection = get_connection()
    try:
        existing = connection.execute(
            "SELECT COUNT(*) AS count FROM employees"
        ).fetchone()

        # Bootstrapping the very first Super Admin: no auth required.
        if existing["count"] == 0:
            if employee.role != "Super Admin":
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="First employee must be a Super Admin.",
                )
            password_hash = hash_password(employee.password)

            connection.execute(
                """
                INSERT INTO employees (email, password_hash, role, is_active)
                VALUES (?, ?, ?, 1)
                """,
                (employee.email, password_hash, employee.role),
            )
            connection.commit()

            return {
                "message": "Super Admin initialized successfully.",
                "email": employee.email,
                "role": employee.role,
            }

        # After bootstrap, creating a Super Admin requires an existing Super Admin.
        if current_employee is None or current_employee.role != "Super Admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only a Super Admin can create another Super Admin.",
            )

        if employee.role != "Super Admin":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Employee must be a Super Admin.",
            )

        password_hash = hash_password(employee.password)

        connection.execute(
            """
            INSERT INTO employees (email, password_hash, role, is_active)
            VALUES (?, ?, ?, 1)
            """,
            (employee.email, password_hash, employee.role),
        )
        connection.commit()

        return {
            "message": "Super Admin initialized successfully.",
            "email": employee.email,
            "role": employee.role,
        }

    except HTTPException:
        connection.rollback()
        raise
    except Exception:
        connection.rollback()
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail="Unable to initialize Super Admin."
        )
    finally:
        connection.close()


@app.get("/api/employees/me")
def get_current_employee_info(current: Employee = Depends(get_current_employee)):
    """Return the currently authenticated employee's profile."""
    return {
        "id": current.id,
        "email": current.email,
        "role": current.role,
        "is_active": current.is_active,
    }


@app.get("/api/me")
def get_current_user(current: Employee = Depends(get_current_employee)):
    """Return minimal safe profile for the current employee (name/email/role only)."""
    return {
        "email": current.email,
        "role": current.role,
        "name": current.name,
    }


# ==========================================
# VALIDATE AGENT INVITATION
# ==========================================

@app.get("/api/agent-invitation/validate")
def validate_invitation(token: str):

    token_hash = hashlib.sha256(
        token.encode()
    ).hexdigest()

    connection = get_connection()

    try:

        invitation = connection.execute(
            """
            SELECT status
            FROM invitations
            WHERE token_hash = ?
            """,
            (token_hash,)
        ).fetchone()

        if not invitation:
            raise HTTPException(
                status_code=404,
                detail="Invalid or expired registration link."
            )

        if invitation["status"] not in [
            "Link Generated",
            "Details Submitted"
        ]:
            raise HTTPException(
                status_code=403,
                detail="This registration link has already been completed."
            )

        return {
            "valid": True,
            "message": "Registration link verified.",
            "status": invitation["status"]
        }

    finally:
        connection.close()


# ==========================================
# GENERATE INVITATION
# ==========================================

@app.post("/api/invitations")
def create_invitation(
    invitation: InvitationCreate,
    current_employee: Employee = Depends(get_current_employee),
    _: None = Depends(require_role(["BD Executive"])),
):

    member_id = invitation.member_id.strip() if invitation.member_id else None

    if member_id is not None and len(member_id) > 50:
        raise HTTPException(
            status_code=400,
            detail="Enter a valid Member ID."
        )

    if member_id is None:
        member_id = f"MF-{uuid.uuid4().hex[:10].upper()}"

    connection = get_connection()

    raw_token = secrets.token_urlsafe(32)

    token_hash = hashlib.sha256(
        raw_token.encode()
    ).hexdigest()

    try:

        connection.execute(
            """
            INSERT INTO invitations (
                member_id,
                token_hash,
                agent_email,
                agent_name
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                member_id,
                token_hash,
                invitation.agent_email,
                invitation.agent_name,
            )
        )

        connection.commit()

        # Never return the raw invitation token in the API response.
        # The token is delivered out-of-band (email) and verified by hash.

        # Send invitation email (optional — never blocks the flow)
        if invitation.send_email and invitation.agent_email:
            upload_link = (
                f"{APP_BASE_URL}/agent/?token={raw_token}"
            )
            send_invitation_email(
                agent_email=invitation.agent_email,
                agent_name=invitation.agent_name or member_id,
                member_id=member_id,
                upload_link=upload_link,
                sender_email=SMTP_FROM_EMAIL,
            )

        # Securely capture for tests if enabled
        if os.getenv("AGENTFLOW_TEST_MODE") == "1":
             _test_captured_invitations[member_id] = {
                "raw_token": raw_token,
                "upload_link": f"{APP_BASE_URL}/agent/?token={raw_token}"
            }

        return {
            "id": member_id,
            "message": "Upload invitation generated successfully",
            "member_id": member_id,
            "status": "Link Generated",
            "expires_at": (
                datetime.now(timezone.utc) + timedelta(days=7)
            ).isoformat(),
        }

    except Exception as error:

        connection.rollback()

        if "UNIQUE constraint failed" in str(error):
            raise HTTPException(
                status_code=409,
                detail="This Member ID already has an invitation."
            )

        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail="Unable to generate invitation."
        )

    finally:
        connection.close()

    @app.get("/api/agent-invitation/validate/{rid}")
    def validate_invitation_by_rid(rid: str, current_employee: Employee = Depends(get_current_employee)):
        """Validate invitation by invitation ID (path parameter)"""
        token_hash = hashlib.sha256(rid.encode()).hexdigest()

        connection = get_connection()
        try:
            invitation = connection.execute(
                """
                SELECT status
                FROM invitations
                WHERE token_hash = ?
                """,
                (token_hash,)
            ).fetchone()
        finally:
            connection.close()

        if not invitation:
            raise HTTPException(
                status_code=404,
                detail="Invalid or expired registration link."
            )

        if invitation["status"] not in [
            "Link Generated",
            "Details Submitted"
        ]:
            raise HTTPException(
                status_code=403,
                detail="This registration link has already been completed."
            )

        return {
            "valid": True,
            "message": "Registration link verified.",
            "status": invitation["status"]
        }

# ==========================================
# RETRIEVE EXISTING INVITATIONS
# ==========================================

@app.get("/api/invitations")
def get_invitations(
    current_employee: Employee = Depends(get_current_employee),
    _: None = Depends(require_role(["Super Admin", "BD Executive"])),
):

    connection = get_connection()

    try:

        invitations = connection.execute(
            """
            SELECT member_id, status, created_at, expires_at, revoked_at
            FROM invitations
            ORDER BY id DESC
            """
        ).fetchall()

        return [
            {
                "member_id": item["member_id"],
                "status": item["status"],
                "created_at": item["created_at"],
                "expires_at": item["expires_at"],
                "revoked_at": item["revoked_at"]
            }
            for item in invitations
        ]

    finally:
        connection.close()


@app.patch("/api/invitations/{member_id}/revoke")
def revoke_invitation(
    member_id: str,
    current_employee: Employee = Depends(get_current_employee),
    _: None = Depends(require_role(["Super Admin", "BD Executive"])),
):
    connection = get_connection()

    try:
        invitation = connection.execute(
            "SELECT member_id, status FROM invitations WHERE member_id = ?",
            (member_id,),
        ).fetchone()

        if not invitation:
            raise HTTPException(status_code=404, detail="Invitation not found.")

        connection.execute(
            """
            UPDATE invitations
            SET status = 'Revoked', revoked_at = datetime('now'),
                token = NULL, token_hash = NULL
            WHERE member_id = ?
            """,
            (member_id,),
        )

        connection.execute(
            """
            INSERT INTO review_history
                (member_id, action, previous_status, new_status, employee_email, remarks)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                member_id,
                "Invitation Revoked",
                invitation["status"],
                "Revoked",
                current_employee.email,
                f"Revoked by {current_employee.email}",
            ),
        )

        connection.commit()

        return {
            "message": "Invitation revoked successfully.",
            "member_id": member_id,
            "status": "Revoked",
        }

    finally:
        connection.close()


@app.post("/api/invitations/{member_id}/regenerate")
def regenerate_invitation(
    member_id: str,
    current_employee: Employee = Depends(get_current_employee),
    _: None = Depends(require_role(["Super Admin", "BD Executive"])),
):
    connection = get_connection()

    try:
        invitation = connection.execute(
            "SELECT member_id, status FROM invitations WHERE member_id = ?",
            (member_id,),
        ).fetchone()

        if not invitation:
            raise HTTPException(status_code=404, detail="Invitation not found.")

        raw_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
        expires_at = datetime.now(timezone.utc) + timedelta(days=7)

        connection.execute(
            """
            UPDATE invitations
            SET token_hash = ?, status = 'Link Generated',
                expires_at = ?, revoked_at = NULL
            WHERE member_id = ?
            """,
            (token_hash, expires_at.isoformat(), member_id),
        )

        connection.execute(
            """
            INSERT INTO review_history
                (member_id, action, previous_status, new_status, employee_email, remarks)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                member_id,
                "Invitation Regenerated",
                invitation["status"],
                "Link Generated",
                current_employee.email,
                f"Regenerated by {current_employee.email}",
            ),
        )

        connection.commit()

        # Never return the raw invitation token in the API response.
        # The token is delivered out-of-band (email) and verified by hash.
        return {
            "message": "Invitation regenerated successfully.",
            "member_id": member_id,
            "status": "Link Generated",
            "expires_at": expires_at.isoformat(),
        }

    finally:
        connection.close()


# ==========================================
# SUBMIT TRAVEL AGENT DETAILS
# ==========================================

@app.post("/api/agent-submission")
def submit_agent_details(data: AgentSubmission):

    token_hash = hashlib.sha256(
        data.token.encode()
    ).hexdigest()

    connection = get_connection()

    try:

        invitation = connection.execute(
            """
            SELECT member_id, status
            FROM invitations
            WHERE token_hash = ?
            """,
            (token_hash,)
        ).fetchone()

        if not invitation:
            raise HTTPException(
                status_code=404,
                detail="Invalid registration link."
            )

        member_id = invitation["member_id"]

        # If details were already submitted,
        # allow the TA to continue to document upload.

        existing = connection.execute(
            """
            SELECT id
            FROM agent_submissions
            WHERE member_id = ?
            """,
            (member_id,)
        ).fetchone()

        if existing:

            if invitation["status"] == "Details Submitted":
                return {
                    "message": "Details already submitted.",
                    "status": "Details Submitted"
                }

            raise HTTPException(
                status_code=409,
                detail="Your registration has already been submitted."
            )

        if invitation["status"] != "Link Generated":
            raise HTTPException(
                status_code=403,
                detail="This invitation is not active."
            )

        connection.execute(
            """
            INSERT INTO agent_submissions (
                member_id,
                owner_name,
                email,
                phone,
                business_type,
                business_name,
                registered_address
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                member_id,
                data.owner_name.strip(),
                str(data.email),
                data.phone.strip(),
                data.business_type,
                data.business_name.strip(),
                data.registered_address.strip()
            )
        )

        connection.execute(
            """
            UPDATE invitations
            SET status = 'Details Submitted'
            WHERE member_id = ?
            """,
            (member_id,)
        )

        connection.commit()

        return {
            "message": "Your details have been submitted successfully.",
            "status": "Details Submitted"
        }

    except HTTPException:
        connection.rollback()
        raise

    except Exception:
        connection.rollback()
        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail="Unable to save your details."
        )

    finally:
        connection.close()


# ==========================================
# DOCUMENT UPLOAD API
# ==========================================

@app.post("/api/agent-documents")
async def upload_agent_documents(

    token: str = Form(...),

    document_types: list[str] = Form(...),

    files: list[UploadFile] = File(...),

    has_gst: str = Form("")

):

    token_hash = hashlib.sha256(
        token.encode()
    ).hexdigest()

    connection = get_connection()

    saved_files = []

    try:

        # Find invitation

        invitation = connection.execute(
            """
            SELECT member_id, status
            FROM invitations
            WHERE token_hash = ?
            """,
            (token_hash,)
        ).fetchone()

        if not invitation:
            raise HTTPException(
                status_code=404,
                detail="Invalid registration link."
            )

        member_id = invitation["member_id"]

        if invitation["status"] != "Details Submitted":
            raise HTTPException(
                status_code=403,
                detail="This registration is not ready for document upload."
            )

        # Retrieve agent details

        agent = connection.execute(
            """
            SELECT
                business_type,
                business_name,
                owner_name,
                registered_address
            FROM agent_submissions
            WHERE member_id = ?
            """,
            (member_id,)
        ).fetchone()

        if not agent:
            raise HTTPException(
                status_code=404,
                detail="Agent details not found."
            )

        business_type = agent["business_type"]

        # Document requirements

        requirements = {

            "Freelancer": {
                "aadhaar": "id",
                "personal_pan": "id"
            },

            "Sole Proprietorship": {
                "aadhaar": "id",
                "personal_pan": "id",
                "udyam_certificate": "certificate"
            },

            "Partnership": {
                "aadhaar": "id",
                "personal_pan": "id",
                "partnership_deed": "certificate",
                "company_pan": "id",
                "gst_certificate": "certificate"
            },

            "Company": {
                "aadhaar": "id",
                "personal_pan": "id",
                "company_pan": "id",
                "incorporation_certificate": "certificate",
                "gst_certificate": "certificate"
            }

        }

        if business_type not in requirements:
            raise HTTPException(
                status_code=400,
                detail="Invalid business type."
            )

        required_docs = requirements[business_type]

        # GST requirements for Freelancer and Proprietorship

        if business_type in [
            "Freelancer",
            "Sole Proprietorship"
        ]:

            if has_gst == "yes":

                required_docs["gst_certificate"] = "certificate"

            elif has_gst != "no":

                raise HTTPException(
                    status_code=400,
                    detail="Please specify whether you have GST registration."
                )

        # Validate document list

        if len(document_types) != len(set(document_types)):
            raise HTTPException(
                status_code=400,
                detail="Duplicate document uploads detected."
            )

        if set(document_types) != set(required_docs.keys()):
            raise HTTPException(
                status_code=400,
                detail="Please upload all required documents."
            )

        if len(files) != len(document_types):
            raise HTTPException(
                status_code=400,
                detail="Document information does not match uploaded files."
            )

        # Validate Member ID for folder creation

        if not re.fullmatch(r"[A-Za-z0-9_-]{1,50}", member_id):
            raise HTTPException(
                status_code=400,
                detail="Member ID contains unsupported characters."
            )

        member_folder = STORAGE_DIR / member_id

        member_folder.mkdir(
            parents=True,
            exist_ok=True
        )

        # Save uploaded documents

        for document_type, uploaded_file in zip(
            document_types,
            files
        ):

            original_name = Path(
                uploaded_file.filename or ""
            ).name

            extension = Path(
                original_name
            ).suffix.lower()

            if not original_name or not extension:
                raise HTTPException(
                    status_code=400,
                    detail="Invalid filename."
                )

            if required_docs[document_type] == "id":
                allowed_extensions = ID_EXTENSIONS
            else:
                allowed_extensions = CERTIFICATE_EXTENSIONS

            if extension not in allowed_extensions:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid file format for {document_type}."
                )

            content = await uploaded_file.read()

            if not content:
                raise HTTPException(
                    status_code=400,
                    detail=f"{document_type} is empty."
                )

            if len(content) > MAX_FILE_SIZE:
                raise HTTPException(
                    status_code=400,
                    detail=f"{document_type} exceeds the 10 MB limit."
                )

            stored_filename = (
                f"{document_type}_{uuid.uuid4().hex}{extension}"
            )

            destination = member_folder / stored_filename

            with open(destination, "wb") as file:
                file.write(content)

            saved_files.append(str(destination))

            connection.execute(
                """
                INSERT INTO documents (
                    member_id,
                    document_type,
                    original_filename,
                    stored_filename,
                    file_path,
                    content_type
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    member_id,
                    document_type,
                    original_name,
                    stored_filename,
                    str(destination),
                    uploaded_file.content_type
                )
            )

            await uploaded_file.close()

        # Generate GST declaration

        if has_gst == "no":

            declaration = (
                f"Mr. {agent['owner_name']} "
                f"(Name of Owner) is an authorized signatory of "
                f"{agent['business_name']} "
                f"(Company Name) and The entity is not registered in GST. "
                f"The Registered Address of the entity is "
                f"{agent['registered_address']}"
            )

            declaration_path = (
                member_folder / "gst_declaration.txt"
            )

            declaration_path.write_text(
                declaration,
                encoding="utf-8"
            )

            saved_files.append(str(declaration_path))

            connection.execute(
                """
                INSERT INTO documents (
                    member_id,
                    document_type,
                    original_filename,
                    stored_filename,
                    file_path,
                    content_type
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    member_id,
                    "gst_declaration",
                    "GST Declaration",
                    "gst_declaration.txt",
                    str(declaration_path),
                    "text/plain"
                )
            )

        # Update registration status

        connection.execute(
            """
            UPDATE invitations
            SET status = 'Documents Submitted'
            WHERE member_id = ?
            """,
            (member_id,)
        )

        connection.commit()

        # Notify KYC team of new submission (optional — never blocks the flow)
        try:
            agent = connection.execute(
                """
                SELECT agent_name, agent_email
                FROM invitations
                WHERE member_id = ?
                """,
                (member_id,)
            ).fetchone()
            if agent and agent["agent_email"]:
                docs = connection.execute(
                    """
                    SELECT document_type, original_filename
                    FROM documents
                    WHERE member_id = ?
                    ORDER BY id
                    """,
                    (member_id,)
                ).fetchall()
                document_list = "\n".join(
                    f"- {d['document_type']}: {d['original_filename']}" for d in docs
                ) or "(no documents listed)"
                employee_link = (
                    f"{APP_BASE_URL}/admin/agents/{member_id}/documents"
                )
                send_kyc_submission_email(
                    kyc_email=KYC_TEAM_EMAIL,
                    agent_name=agent["agent_name"] or member_id,
                    member_id=member_id,
                    business_name=data.get("business_name", member_id),
                    business_type=data.get("business_type", ""),
                    agent_email=agent["agent_email"] or "",
                    phone=data.get("phone", ""),
                    document_list=document_list,
                    employee_only_link=employee_link,
                )
        except Exception:
            traceback.print_exc()

        return {
            "success": True,
            "message": "Documents uploaded successfully.",
            "member_id": member_id,
            "status": "Documents Submitted"
        }

    except HTTPException:

        connection.rollback()

        for file_path in saved_files:
            if os.path.exists(file_path):
                os.remove(file_path)

        raise

    except Exception:

        connection.rollback()

        for file_path in saved_files:
            if os.path.exists(file_path):
                os.remove(file_path)

        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail="Unable to upload documents."
        )

    finally:
        connection.close()
# ==========================================
# ADMIN DASHBOARD APIs
# ==========================================

@app.get("/api/admin/dashboard")
def admin_dashboard_stats(
    current_employee: Employee = Depends(get_current_employee),
    _: None = Depends(require_role(["Super Admin", "KYC Admin", "BD Executive"])),
):

    connection = get_connection()

    try:
        total_agents = connection.execute("""
            SELECT COUNT(*) AS total
            FROM agent_submissions
        """).fetchone()["total"]

        pending_kyc = connection.execute("""
            SELECT COUNT(*) AS total
            FROM invitations
            WHERE status IN ('Link Generated', 'Details Submitted')
        """).fetchone()["total"]

        documents_received = connection.execute("""
            SELECT COUNT(DISTINCT member_id) AS total
            FROM documents
        """).fetchone()["total"]

        total_documents = connection.execute("""
            SELECT COUNT(*) AS total
            FROM documents
        """).fetchone()["total"]

        return {
            "total_agents": total_agents,
            "pending_kyc": pending_kyc,
            "documents_received": documents_received,
            "total_documents": total_documents
        }

    finally:
        connection.close()


@app.get("/api/admin/agents")
def admin_get_agents(
    current_employee: Employee = Depends(get_current_employee),
    _: None = Depends(require_role(["Super Admin", "KYC Admin", "BD Executive"])),
):

    connection = get_connection()

    try:
        rows = connection.execute("""
            SELECT
                i.member_id,
                i.status,
                i.created_at,
                a.owner_name,
                a.email,
                a.phone,
                a.business_type,
                a.business_name,
                a.registered_address,
                a.submitted_at,
                (
                    SELECT COUNT(*)
                    FROM documents d
                    WHERE d.member_id = i.member_id
                ) AS document_count,
                i.expires_at,
                i.revoked_at
            FROM invitations i
            LEFT JOIN agent_submissions a
                ON i.member_id = a.member_id
            ORDER BY i.id DESC
        """).fetchall()

        return [
            {
                "member_id": row["member_id"],
                "status": row["status"],
                "owner_name": row["owner_name"],
                "email": row["email"],
                "phone": row["phone"],
                "business_type": row["business_type"],
                "business_name": row["business_name"],
                "registered_address": row["registered_address"],
                "created_at": row["created_at"],
                "submitted_at": row["submitted_at"],
                "document_count": row["document_count"],
                "expires_at": row["expires_at"],
                "revoked_at": row["revoked_at"]
            }
            for row in rows
        ]

    finally:
        connection.close()

@app.get("/api/admin/kyc-submissions")
def admin_get_kyc_submissions(
    current_employee: Employee = Depends(get_current_employee),
    _: None = Depends(require_role(["Super Admin", "KYC Admin", "BD Executive"])),
):

    connection = get_connection()

    try:
        rows = connection.execute("""
            SELECT
                i.member_id,
                i.status,
                i.created_at,
                a.owner_name,
                a.business_type,
                a.business_name,
                (
                    SELECT COUNT(*)
                    FROM documents d
                    WHERE d.member_id = i.member_id
                ) AS document_count
            FROM invitations i
            LEFT JOIN agent_submissions a
                ON i.member_id = a.member_id
            ORDER BY i.id DESC
        """).fetchall()

        return [
            {
                "member_id": row["member_id"],
                "status": row["status"],
                "owner_name": row["owner_name"],
                "business_type": row["business_type"],
                "business_name": row["business_name"],
                "created_at": row["created_at"],
                "document_count": row["document_count"]
            }
            for row in rows
        ]

    finally:
        connection.close()


@app.get("/api/admin/documents")
def admin_get_documents(
    current_employee: Employee = Depends(get_current_employee),
    _: None = Depends(require_role(["Super Admin", "KYC Admin", "BD Executive"])),
):

    connection = get_connection()

    try:
        rows = connection.execute("""
            SELECT
                d.id,
                d.member_id,
                d.document_type,
                d.original_filename,
                d.uploaded_at
            FROM documents d
            ORDER BY d.id DESC
        """).fetchall()

        return [
            {
                "id": row["id"],
                "member_id": row["member_id"],
                "document_type": row["document_type"],
                "original_filename": row["original_filename"],
                "uploaded_at": row["uploaded_at"]
            }
            for row in rows
        ]

    finally:
        connection.close()


# ==========================================
# ADMIN DOCUMENT MANAGEMENT APIs
# ==========================================

from fastapi.responses import FileResponse
from pathlib import Path


@app.get("/api/admin/agents/{member_id}/documents")
def get_agent_documents(
    member_id: str,
    current_employee: Employee = Depends(get_current_employee),
    _: None = Depends(require_role(["Super Admin", "KYC Admin", "BD Executive"])),
):

    connection = get_connection()

    try:
        documents = connection.execute(
            """
            SELECT
                id,
                document_type,
                original_filename,
                stored_filename,
                content_type
            FROM documents
            WHERE member_id = ?
            ORDER BY id ASC
            """,
            (member_id,)
        ).fetchall()

        return [
            {
                "id": document["id"],
                "document_type": document["document_type"],
                "original_filename": document["original_filename"],
                "content_type": document["content_type"],
                "preview_url": (
                    f"/api/admin/documents/{document['id']}/view"
                ),
                "download_url": (
                    f"/api/admin/documents/{document['id']}/download"
                )
            }
            for document in documents
        ]

    finally:
        connection.close()


def get_document_file(document_id: int, member_id: str | None = None):

    connection = get_connection()

    try:
        if member_id is not None:
            document = connection.execute(
                """
                SELECT file_path, original_filename, content_type
                FROM documents
                WHERE id = ? AND member_id = ?
                """,
                (document_id, member_id)
            ).fetchone()
        else:
            document = connection.execute(
                """
                SELECT file_path, original_filename, content_type
                FROM documents
                WHERE id = ?
                """,
                (document_id,)
            ).fetchone()

        if not document:
            raise HTTPException(
                status_code=404,
                detail="Document not found."
            )

        file_path = Path(document["file_path"]).resolve()
        current_storage_path = STORAGE_DIR.resolve()
        legacy_storage_path = LEGACY_STORAGE_DIR.resolve()

        # Existing documents live under LEGACY_STORAGE_DIR (pre-hardening location).
        # Allow either location so previously uploaded documents stay accessible
        # without moving or deleting any existing files. New uploads are written
        # only to STORAGE_DIR (kept outside any publicly served directory).
        if not (
            file_path.is_relative_to(current_storage_path)
            or file_path.is_relative_to(legacy_storage_path)
        ):
            raise HTTPException(
                status_code=403,
                detail="Invalid document location."
            )

        if not file_path.is_file():
            raise HTTPException(
                status_code=404,
                detail="Document file is missing from storage."
            )

        return (
            file_path,
            document["original_filename"],
            document["content_type"]
        )

    finally:
        connection.close()


@app.get("/api/admin/documents/{document_id}/view")
def view_agent_document(
    document_id: int,
    current_employee: Employee = Depends(get_current_employee),
    _: None = Depends(require_role(["Super Admin", "KYC Admin", "BD Executive"])),
):

    # All document-reviewing roles may view/download documents. Listing all
    # documents is already available to these roles, so document IDs are not a
    # secret; authentication on the endpoint prevents public access.

    if current_employee.role not in ("Super Admin", "KYC Admin", "BD Executive"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions to view documents directly.",
        )

    file_path, filename, content_type = get_document_file(document_id)

    return FileResponse(
        path=file_path,
        media_type=content_type or "application/octet-stream",
        filename=filename,
        content_disposition_type="inline"
    )


@app.get("/api/admin/documents/{document_id}/download")
def download_agent_document(
    document_id: int,
    current_employee: Employee = Depends(get_current_employee),
    _: None = Depends(require_role(["Super Admin", "KYC Admin", "BD Executive"])),
):

    if current_employee.role not in ("Super Admin", "KYC Admin", "BD Executive"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions to download documents directly.",
        )

    file_path, filename, content_type = get_document_file(document_id)

    return FileResponse(
        path=file_path,
        media_type=content_type or "application/octet-stream",
        filename=filename,
        content_disposition_type="attachment"
    )


@app.get("/api/documents/download/{document_id}")
def download_public_document(
    document_id: int,
    current_employee: Employee = Depends(get_current_employee),
):
    """Download a document by ID — authentication required."""

    connection = get_connection()
    row = connection.execute(
        "SELECT file_path, original_filename, mime_type FROM documents WHERE id = ?",
        (document_id,),
    ).fetchone()
    connection.close()

    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    return FileResponse(
        path=row[0],
        media_type=row[2] or "application/octet-stream",
        filename=row[1],
        content_disposition_type="attachment"
    )
# ==========================================
# KYC REVIEW MANAGEMENT APIs
# ==========================================

from datetime import datetime


VALID_REVIEW_STATUSES = [
    "Pending Review",
    "Approved",
    "Rejected"
]


@app.post("/api/admin/agents/{member_id}/review")
def update_kyc_review(
    member_id: str,
    data: dict,
    current_employee: Employee = Depends(get_current_employee),
    _: None = Depends(require_role(["Super Admin", "KYC Admin"])),
):
    new_status = data.get("status")
    remarks = data.get("remarks", "").strip()
    employee_email = data.get("employee_email", "demo-admin@travclan.com")

    if new_status not in VALID_REVIEW_STATUSES:
        raise HTTPException(
            status_code=400,
            detail="Invalid KYC review status."
        )

    if new_status == "Rejected" and not remarks:
        raise HTTPException(
            status_code=400,
            detail="Please provide a rejection reason."
        )

    connection = get_connection()

    try:
        invitation = connection.execute(
            """
            SELECT status
            FROM invitations
            WHERE member_id = ?
            """,
            (member_id,)
        ).fetchone()

        if not invitation:
            raise HTTPException(
                status_code=404,
                detail="Agent not found."
            )

        if invitation["status"] not in [
            "Documents Submitted",
            "Pending Review",
            "Approved",
            "Rejected"
        ]:
            raise HTTPException(
                status_code=400,
                detail="Agent has not submitted all required documents."
            )

        previous_status = invitation["status"]

        connection.execute(
            """
            UPDATE invitations
            SET status = ?
            WHERE member_id = ?
            """,
            (new_status, member_id)
        )

        connection.execute(
            """
            INSERT INTO review_history (
                member_id,
                action,
                previous_status,
                new_status,
                employee_email,
                remarks
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                member_id,
                "KYC Review",
                previous_status,
                new_status,
                employee_email,
                remarks
            )
        )

        connection.commit()

        # Notify the agent of KYC outcome (optional — never blocks the flow)
        try:
            agent = connection.execute(
                """
                SELECT agent_name, agent_email, status
                FROM invitations
                WHERE member_id = ?
                """,
                (member_id,)
            ).fetchone()

            if agent and agent["agent_email"]:
                agent_name = agent["agent_name"] or member_id
                agent_email = agent["agent_email"]

                if new_status == "Rejected":
                    send_resubmission_email(
                        agent_email=agent_email,
                        agent_name=agent_name,
                        member_id=member_id,
                        remarks=remarks,
                    )

                if new_status in ("Approved", "Rejected"):
                    send_decision_email(
                        agent_email=agent_email,
                        agent_name=agent_name,
                        member_id=member_id,
                        decision=new_status,
                        remarks=remarks,
                    )
        except Exception:
            traceback.print_exc()

        return {
            "success": True,
            "member_id": member_id,
            "previous_status": previous_status,
            "new_status": new_status,
            "message": "KYC review status updated successfully."
        }

    except HTTPException:
        connection.rollback()
        raise

    except Exception:
        connection.rollback()
        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail="Unable to update KYC review."
        )

    finally:
        connection.close()


# ==========================================
# GET KYC REVIEW HISTORY
# ==========================================

@app.get("/api/admin/agents/{member_id}/review-history")
def get_kyc_review_history(
    member_id: str,
    current_employee: Employee = Depends(get_current_employee),
    _: None = Depends(require_role(["Super Admin", "KYC Admin", "BD Executive"])),
):

    connection = get_connection()

    try:
        history = connection.execute(
            """
            SELECT *
            FROM review_history
            WHERE member_id = ?
            ORDER BY id DESC
            """,
            (member_id,)
        ).fetchall()

        return [dict(row) for row in history]

    finally:
        connection.close()


# ==========================================
# MARK DOCUMENTS AS VERIFIED OR INVALID
# ==========================================

@app.post("/api/admin/agents/{member_id}/document-review")
def review_agent_document(
    member_id: str,
    data: dict,
    current_employee: Employee = Depends(get_current_employee),
    _: None = Depends(require_role(["Super Admin", "KYC Admin"])),
):

    document_type = data.get("document_type")
    verification_status = data.get("verification_status")
    remarks = data.get("remarks", "").strip()

    allowed_statuses = [
        "Verified",
        "Invalid Document",
        "Missing Document"
    ]

    if verification_status not in allowed_statuses:
        raise HTTPException(
            status_code=400,
            detail="Invalid document verification status."
        )

    connection = get_connection()

    try:
        invitation = connection.execute(
            """
            SELECT member_id
            FROM invitations
            WHERE member_id = ?
            """,
            (member_id,)
        ).fetchone()

        if not invitation:
            raise HTTPException(
                status_code=404,
                detail="Agent not found."
            )

        document = connection.execute(
            """
            SELECT id
            FROM documents
            WHERE member_id = ? AND document_type = ?
            """,
            (member_id, document_type)
        ).fetchone()

        if not document:
            raise HTTPException(
                status_code=404,
                detail="Document not found."
            )

        existing = connection.execute(
            """
            SELECT id
            FROM document_reviews
            WHERE member_id = ? AND document_type = ?
            """,
            (member_id, document_type)
        ).fetchone()

        if existing:
            connection.execute(
                """
                UPDATE document_reviews
                SET verification_status = ?,
                    remarks = ?,
                    reviewed_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (
                    verification_status,
                    remarks,
                    existing["id"]
                )
            )

        else:
            connection.execute(
                """
                INSERT INTO document_reviews (
                    member_id,
                    document_type,
                    verification_status,
                    remarks,
                    reviewed_at
                )
                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                """,
                (
                    member_id,
                    document_type,
                    verification_status,
                    remarks
                )
            )

        connection.commit()

        # Notify the agent when a document needs resubmission (optional — never blocks the flow)
        try:
            if verification_status == "Invalid Document":
                invitation = connection.execute(
                    """
                    SELECT agent_name, agent_email
                    FROM invitations
                    WHERE member_id = ?
                    """,
                    (member_id,)
                ).fetchone()

                if invitation and invitation["agent_email"]:
                    send_resubmission_email(
                        agent_email=invitation["agent_email"],
                        agent_name=invitation["agent_name"] or member_id,
                        member_id=member_id,
                        remarks=remarks or "Please re-upload this document.",
                    )
        except Exception:
            traceback.print_exc()

        return {
            "success": True,
            "message": "Document review saved."
        }

    except HTTPException:
        connection.rollback()
        raise

    except Exception:
        connection.rollback()
        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail="Unable to save document review."
        )

    finally:
        connection.close()

@app.get("/api/admin/agents/{member_id}/document-reviews")
def get_document_reviews(
    member_id: str,
    current_employee: Employee = Depends(get_current_employee),
    _: None = Depends(require_role(["Super Admin", "KYC Admin", "BD Executive"])),
):

    connection = get_connection()

    try:
        reviews = connection.execute(
            """
            SELECT document_type, verification_status, remarks,
                   reviewed_by, reviewed_at
            FROM document_reviews
            WHERE member_id = ?
            """,
            (member_id,)
        ).fetchall()

        return [dict(row) for row in reviews]

    finally:
        connection.close()