"""Demo authentication routes."""

from fastapi import APIRouter, Header, HTTPException

from backend.config import settings
from backend.schemas import LoginRequest, LoginResponse, UserProfile
from backend.utils.security import (
    create_session_token,
    get_session_user,
    revoke_session_token,
    verify_demo_credentials,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest):
    if not verify_demo_credentials(payload.email, payload.password):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    token = create_session_token(
        email=settings.DEMO_AGENT_EMAIL,
        name=settings.DEMO_AGENT_NAME,
        role=settings.DEMO_AGENT_ROLE,
    )
    return LoginResponse(
        token=token,
        user=UserProfile(
            email=settings.DEMO_AGENT_EMAIL,
            name=settings.DEMO_AGENT_NAME,
            role=settings.DEMO_AGENT_ROLE,
        ),
    )


@router.post("/demo-login", response_model=LoginResponse)
def demo_login():
    """One-click sandboxed demo access for Arrow Stack internship review."""
    token = create_session_token(
        email=settings.DEMO_AGENT_EMAIL,
        name=settings.DEMO_AGENT_NAME,
        role=settings.DEMO_AGENT_ROLE,
    )
    return LoginResponse(
        token=token,
        user=UserProfile(
            email=settings.DEMO_AGENT_EMAIL,
            name=settings.DEMO_AGENT_NAME,
            role=settings.DEMO_AGENT_ROLE,
        ),
    )


@router.get("/me")
def me(authorization: str | None = Header(default=None)):
    if authorization and authorization.lower().startswith("bearer "):
        user = get_session_user(authorization[7:].strip())
        if user:
            return {"authenticated": True, "user": user}
    return {"authenticated": False, "user": None}


@router.post("/logout")
def logout(authorization: str | None = Header(default=None)):
    if authorization and authorization.lower().startswith("bearer "):
        revoke_session_token(authorization[7:].strip())
    return {"ok": True, "message": "Signed out."}
