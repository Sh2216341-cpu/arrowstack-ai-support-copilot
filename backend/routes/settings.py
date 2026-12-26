"""Settings & health diagnostic routes (NEVER exposes raw API keys)."""

import os
import re
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.ai.gemini_client import GeminiClient, GeminiConfigurationError
from backend.config import BASE_DIR, settings
from backend.database import get_db
from backend.models import AppSetting
from backend.schemas import SettingsUpdateRequest
from backend.services.kb_service import kb_service
from backend.utils.security import mask_api_key


class ApiKeyUpdateRequest(BaseModel):
    api_key: str = Field(..., min_length=15, max_length=300)

router = APIRouter(prefix="/api/settings", tags=["Settings"])


def _get_all_settings(db: Session) -> dict:
    rows = {r.key: r.value for r in db.query(AppSetting).all()}
    return {
        "rag_top_k": int(rows.get("rag_top_k", settings.RAG_TOP_K)),
        "rag_min_similarity": float(rows.get("rag_min_similarity", settings.RAG_MIN_SIMILARITY)),
        "chunk_size": int(rows.get("chunk_size", settings.CHUNK_SIZE)),
        "chunk_overlap": int(rows.get("chunk_overlap", settings.CHUNK_OVERLAP)),
        "default_tone": rows.get("default_tone", ""),
        "gemini_model": rows.get("gemini_model", settings.GEMINI_MODEL),
        "gemini_configured": settings.is_gemini_configured,
        "gemini_key_masked": mask_api_key(settings.gemini_api_key),
        "vector_backend": kb_service.get_stats()["vector_backend"],
        "embedding_model": settings.EMBEDDING_MODEL,
        "auto_send_enabled": False,
        "human_review_mandatory": True,
        "app_env": settings.APP_ENV,
    }


@router.get("")
def get_settings(db: Session = Depends(get_db)):
    return {"settings": _get_all_settings(db)}


@router.put("")
def update_settings(payload: SettingsUpdateRequest, db: Session = Depends(get_db)):
    updates = payload.model_dump(exclude_none=True)
    for key, val in updates.items():
        row = db.query(AppSetting).filter(AppSetting.key == key).first()
        if row:
            row.value = str(val)
        else:
            db.add(AppSetting(key=key, value=str(val)))
    db.commit()
    return {"ok": True, "settings": _get_all_settings(db)}


@router.post("/api-key")
def save_gemini_api_key(payload: ApiKeyUpdateRequest):
    """Securely write GEMINI_API_KEY to local .env file (disabled in production)."""
    if settings.APP_ENV.lower() == "production":
        raise HTTPException(
            status_code=403,
            detail="Remote API key editing is disabled in production. Configure GEMINI_API_KEY in your Render Environment Variables dashboard.",
        )
    key = payload.api_key.strip()
    if "\n" in key or "\r" in key or " " in key:
        raise HTTPException(status_code=400, detail="API key cannot contain spaces or newlines.")
    if key == "your_gemini_api_key_here":
        raise HTTPException(status_code=400, detail="Please paste your real Gemini API key.")

    env_path = BASE_DIR / ".env"
    example_path = BASE_DIR / ".env.example"
    if env_path.exists():
        content = env_path.read_text(encoding="utf-8")
    elif example_path.exists():
        content = example_path.read_text(encoding="utf-8")
    else:
        content = ""

    if re.search(r"^GEMINI_API_KEY=.*$", content, flags=re.MULTILINE):
        content = re.sub(r"^GEMINI_API_KEY=.*$", f"GEMINI_API_KEY={key}", content, flags=re.MULTILINE)
    else:
        content = content.rstrip() + f"\nGEMINI_API_KEY={key}\n"

    env_path.write_text(content, encoding="utf-8")
    os.environ["GEMINI_API_KEY"] = key
    settings.GEMINI_API_KEY = key
    return {
        "ok": True,
        "gemini_configured": True,
        "gemini_key_masked": mask_api_key(key),
    }


@router.post("/test-gemini")
def test_gemini_connection(db: Session = Depends(get_db)):
    model_row = db.query(AppSetting).filter(AppSetting.key == "gemini_model").first()
    model_name = model_row.value.strip() if model_row and model_row.value.strip() else settings.GEMINI_MODEL
    client = GeminiClient(model_name=model_name)
    try:
        res = client.test_connection()
        return {"ok": True, "result": res}
    except GeminiConfigurationError as exc:
        return {"ok": False, "error": str(exc), "configured": False}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "configured": True}
