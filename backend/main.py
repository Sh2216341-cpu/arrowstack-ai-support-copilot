"""Main FastAPI application entry point for Arrow Stack — AI Customer Support Copilot."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.config import BASE_DIR, settings
from backend.database import SessionLocal, init_db
from backend.routes import (
    ai,
    auth,
    dashboard,
    evaluation,
    history,
    knowledge_base,
    reviews,
    settings as settings_route,
    tickets,
)
from backend.services.kb_service import kb_service
from backend.services.seed_service import seed_default_settings, seed_synthetic_tickets

FRONTEND_DIR = BASE_DIR / "frontend"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite schema, default settings, synthetic tickets & sample KB docs."""
    init_db()
    db = SessionLocal()
    try:
        seed_default_settings(db)
        seed_synthetic_tickets(db)
        kb_service.seed_sample_documents(db)
    except Exception as exc:
        print(f"[STARTUP WARNING] Non-fatal seeding notice: {exc}")
    finally:
        db.close()
    yield


app = FastAPI(
    title="Arrow Stack — AI Customer Support Copilot",
    description="Knowledge-grounded Generative AI customer support copilot with mandatory human-in-the-loop review.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register API routers
app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(tickets.router)
app.include_router(ai.router)
app.include_router(knowledge_base.router)
app.include_router(reviews.router)
app.include_router(history.router)
app.include_router(evaluation.router)
app.include_router(settings_route.router)


@app.get("/api/health", tags=["Health"])
def health_check():
    stats = kb_service.get_stats()
    return {
        "status": "healthy",
        "app": settings.APP_NAME,
        "gemini_configured": settings.is_gemini_configured,
        "gemini_model": settings.GEMINI_MODEL,
        "kb_stats": stats,
        "auto_send_enabled": False,
    }


# Serve static frontend assets
if (FRONTEND_DIR / "css").exists():
    app.mount("/css", StaticFiles(directory=str(FRONTEND_DIR / "css")), name="css")
if (FRONTEND_DIR / "js").exists():
    app.mount("/js", StaticFiles(directory=str(FRONTEND_DIR / "js")), name="js")
if (FRONTEND_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIR / "assets")), name="assets")
if (FRONTEND_DIR / "pages").exists():
    app.mount("/pages", StaticFiles(directory=str(FRONTEND_DIR / "pages")), name="pages")


@app.get("/", include_in_schema=False)
def serve_index():
    index_path = FRONTEND_DIR / "index.html"
    if index_path.exists():
        return FileResponse(str(index_path))
    return {"message": "Frontend not built yet."}


@app.get("/{full_path:path}", include_in_schema=False)
def spa_fallback(full_path: str):
    if full_path.startswith("api/"):
        return {"detail": "Not Found"}
    candidate = (FRONTEND_DIR / full_path).resolve()
    if FRONTEND_DIR.resolve() in candidate.parents and candidate.is_file():
        return FileResponse(str(candidate))
    index_path = FRONTEND_DIR / "index.html"
    if index_path.exists():
        return FileResponse(str(index_path))
    return {"detail": "Not Found"}
