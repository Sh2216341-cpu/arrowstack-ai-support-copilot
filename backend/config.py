"""Centralized environment and application configuration.

All secrets (like GEMINI_API_KEY) are loaded exclusively from environment
variables / .env file on the server side and are never exposed to the frontend.
"""

from pathlib import Path
import os
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=False)


class Settings:
    """Application settings resolved from environment variables."""

    APP_NAME: str = os.getenv("APP_NAME", "AI Customer Support Copilot")
    APP_ENV: str = os.getenv("APP_ENV", "development")
    APP_HOST: str = os.getenv("APP_HOST", "127.0.0.1")
    APP_PORT: int = int(os.getenv("APP_PORT", "8000"))

    # Database
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL", f"sqlite:///{(BASE_DIR / 'data' / 'support_copilot.db').as_posix()}"
    )

    # Knowledge Base & RAG
    CHROMA_DB_PATH: Path = Path(
        os.getenv("CHROMA_DB_PATH", str(BASE_DIR / "data" / "chroma_db"))
    )
    if not CHROMA_DB_PATH.is_absolute():
        CHROMA_DB_PATH = (BASE_DIR / CHROMA_DB_PATH).resolve()

    UPLOAD_DIR: Path = Path(os.getenv("UPLOAD_DIR", str(BASE_DIR / "data" / "uploads")))
    if not UPLOAD_DIR.is_absolute():
        UPLOAD_DIR = (BASE_DIR / UPLOAD_DIR).resolve()

    SAMPLE_DOCS_DIR: Path = BASE_DIR / "knowledge_base" / "sample_documents"

    EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
    USE_LIGHTWEIGHT_EMBEDDINGS: bool = os.getenv("USE_LIGHTWEIGHT_EMBEDDINGS", "false").lower() in ("1", "true", "yes")
    MAX_UPLOAD_SIZE_MB: int = int(os.getenv("MAX_UPLOAD_SIZE_MB", "10"))
    CHUNK_SIZE: int = int(os.getenv("CHUNK_SIZE", "700"))
    CHUNK_OVERLAP: int = int(os.getenv("CHUNK_OVERLAP", "120"))
    RAG_TOP_K: int = int(os.getenv("RAG_TOP_K", "4"))
    RAG_MIN_SIMILARITY: float = float(os.getenv("RAG_MIN_SIMILARITY", "0.28"))

    # Gemini AI (server-side only — NEVER returned in API responses)
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()

    # Demo auth
    DEMO_AGENT_EMAIL: str = os.getenv("DEMO_AGENT_EMAIL", "agent@arrowstack.demo")
    DEMO_AGENT_PASSWORD: str = os.getenv("DEMO_AGENT_PASSWORD", "ArrowStackDemo!2026")
    DEMO_AGENT_NAME: str = os.getenv("DEMO_AGENT_NAME", "Sarah Chen")
    DEMO_AGENT_ROLE: str = os.getenv("DEMO_AGENT_ROLE", "Senior Support Agent")
    SESSION_SECRET: str = os.getenv("SESSION_SECRET", "dev-local-session-secret-change-me")

    @property
    def is_gemini_configured(self) -> bool:
        """Return True if a non-placeholder Gemini API key is configured."""
        key = self.gemini_api_key
        return bool(key and key != "your_gemini_api_key_here" and len(key) >= 15)

    @property
    def gemini_api_key(self) -> str:
        """Read the latest key from environment (allows hot reload after .env update)."""
        load_dotenv(BASE_DIR / ".env", override=True)
        return os.getenv("GEMINI_API_KEY", "").strip() or self.GEMINI_API_KEY


settings = Settings()

# Ensure runtime directories exist
settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
settings.CHROMA_DB_PATH.mkdir(parents=True, exist_ok=True)
(BASE_DIR / "data").mkdir(parents=True, exist_ok=True)

# Allowed taxonomy constants
TICKET_CATEGORIES = [
    "Technical Support",
    "Billing & Payments",
    "Account Issues",
    "Product Information",
    "General Enquiries",
]

TICKET_PRIORITIES = ["Low", "Medium", "High", "Critical"]

TICKET_STATUSES = ["Open", "In Progress", "Pending Review", "Resolved", "Escalated"]

RESPONSE_STATES = ["Pending Review", "Approved", "Rejected"]

SENTIMENT_VALUES = ["Positive", "Neutral", "Negative"]
