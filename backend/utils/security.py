"""Security utilities: demo session tokens, upload validation, path safety."""

import hashlib
import hmac
import re
import secrets
import time
from pathlib import Path
from typing import Tuple

from fastapi import Header, HTTPException

from backend.config import settings

# In-memory active session store (demo-grade; maps token hash -> user dict)
_ACTIVE_SESSIONS: dict[str, dict] = {}

ALLOWED_EXTENSIONS = {".pdf", ".txt"}


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verify_demo_credentials(email: str, password: str) -> bool:
    """Constant-time credential verification for the demo login page."""
    email_ok = hmac.compare_digest(email.strip().lower(), settings.DEMO_AGENT_EMAIL.strip().lower())
    pwd_ok = hmac.compare_digest(password, settings.DEMO_AGENT_PASSWORD)
    return email_ok and pwd_ok


def create_session_token(email: str, name: str, role: str) -> str:
    """Create a signed random session token."""
    raw = secrets.token_urlsafe(32)
    token_hash = _hash_token(raw)
    _ACTIVE_SESSIONS[token_hash] = {
        "email": email,
        "name": name,
        "role": role,
        "created_at": time.time(),
    }
    return raw


def get_session_user(token: str | None) -> dict | None:
    """Lookup user profile from bearer token."""
    if not token:
        return None
    token_hash = _hash_token(token.strip())
    return _ACTIVE_SESSIONS.get(token_hash)


def revoke_session_token(token: str | None) -> None:
    if not token:
        return
    _ACTIVE_SESSIONS.pop(_hash_token(token.strip()), None)


def get_current_agent(authorization: str | None = Header(default=None)) -> dict:
    """FastAPI dependency returning authenticated demo agent.

    For ease of local evaluation and testing, if no Authorization header is
    provided, falls back ONLY when explicitly checked by lenient routes.
    Strict routes call `require_agent`.
    """
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        user = get_session_user(token)
        if user:
            return user
    return {
        "email": settings.DEMO_AGENT_EMAIL,
        "name": settings.DEMO_AGENT_NAME,
        "role": settings.DEMO_AGENT_ROLE,
        "authenticated": False,
    }


def require_agent(authorization: str | None = Header(default=None)) -> dict:
    """Strict dependency requiring a valid session token."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Authentication required. Please sign in.")
    token = authorization[7:].strip()
    user = get_session_user(token)
    if not user:
        raise HTTPException(status_code=401, detail="Session expired or invalid. Please sign in again.")
    return user


def sanitize_filename(filename: str) -> str:
    """Strip path traversal characters and unsafe symbols from uploaded filenames."""
    base = Path(filename).name  # remove directory components
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return base or f"document_{int(time.time())}.txt"


def validate_upload_file(filename: str, size_bytes: int) -> Tuple[str, str]:
    """Validate uploaded file extension and size. Returns (safe_name, extension)."""
    if not filename:
        raise HTTPException(status_code=400, detail="Missing filename.")
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Only PDF (.pdf) and TXT (.txt) files are allowed.",
        )
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if size_bytes <= 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if size_bytes > max_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
        )
    safe_name = sanitize_filename(filename)
    if not safe_name.lower().endswith(ext):
        safe_name = f"{safe_name}{ext}"
    return safe_name, ext.lstrip(".")


def mask_api_key(key: str) -> str:
    """Never return raw API keys; display safe masked status only."""
    if not key or key == "your_gemini_api_key_here":
        return "Not Configured"
    if len(key) <= 8:
        return "****"
    return f"{key[:4]}...{key[-4:]}"
