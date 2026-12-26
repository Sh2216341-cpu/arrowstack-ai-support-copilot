"""Knowledge Base document upload, listing, search & management routes."""

import time
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import get_db
from backend.models import AppSetting, KBDocument
from backend.schemas import KBSearchRequest
from backend.services.kb_service import kb_service
from backend.utils.security import get_current_agent, validate_upload_file

router = APIRouter(prefix="/api/kb", tags=["Knowledge Base"])


def _serialize_doc(d: KBDocument) -> dict:
    return {
        "id": d.id,
        "filename": d.filename,
        "title": d.title,
        "category": d.category,
        "file_type": d.file_type,
        "file_size_bytes": d.file_size_bytes,
        "chunk_count": d.chunk_count,
        "char_count": d.char_count,
        "status": d.status,
        "is_sample": d.is_sample,
        "uploaded_by": d.uploaded_by,
        "created_at": d.created_at.isoformat() if d.created_at else None,
    }


@router.get("/documents")
def list_documents(db: Session = Depends(get_db)):
    docs = db.query(KBDocument).order_by(KBDocument.created_at.desc()).all()
    return {
        "documents": [_serialize_doc(d) for d in docs],
        "stats": kb_service.get_stats(),
    }


@router.post("/upload", status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(default=""),
    category: str = Form(default="General Enquiries"),
    db: Session = Depends(get_db),
    agent: dict = Depends(get_current_agent),
):
    raw_bytes = await file.read()
    safe_name, ext = validate_upload_file(file.filename or "", len(raw_bytes))

    stored_name = f"{int(time.time())}_{safe_name}"
    dest_path = settings.UPLOAD_DIR / stored_name
    dest_path.write_bytes(raw_bytes)

    cs_row = db.query(AppSetting).filter(AppSetting.key == "chunk_size").first()
    co_row = db.query(AppSetting).filter(AppSetting.key == "chunk_overlap").first()
    chunk_size = int(cs_row.value) if cs_row else settings.CHUNK_SIZE
    chunk_overlap = int(co_row.value) if co_row else settings.CHUNK_OVERLAP

    try:
        doc = kb_service.index_document(
            db,
            file_path=dest_path,
            filename=safe_name,
            title=title.strip() or None,
            category=category.strip() or "General Enquiries",
            file_type=ext,
            is_sample=False,
            uploaded_by=agent["name"],
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
        return {"document": _serialize_doc(doc), "stats": kb_service.get_stats()}
    except Exception as exc:
        if dest_path.exists():
            dest_path.unlink()
        raise HTTPException(status_code=400, detail=f"Failed to process document: {exc}")


@router.get("/documents/{doc_id}/chunks")
def get_chunks(doc_id: int, db: Session = Depends(get_db)):
    doc = db.query(KBDocument).filter(KBDocument.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    chunks = kb_service.get_document_chunks(doc_id)
    return {"document": _serialize_doc(doc), "chunks": chunks}


@router.delete("/documents/{doc_id}")
def remove_document(doc_id: int, db: Session = Depends(get_db)):
    doc = db.query(KBDocument).filter(KBDocument.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    kb_service.delete_document(db, doc)
    return {"ok": True, "message": "Document removed from knowledge base.", "stats": kb_service.get_stats()}


@router.post("/search")
def search_kb(payload: KBSearchRequest):
    try:
        results = kb_service.search(payload.query, top_k=payload.top_k)
        return {"query": payload.query, "results": results, "stats": kb_service.get_stats()}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Knowledge base search failed: {exc}")


@router.post("/reindex")
def reindex_kb(db: Session = Depends(get_db)):
    cs_row = db.query(AppSetting).filter(AppSetting.key == "chunk_size").first()
    co_row = db.query(AppSetting).filter(AppSetting.key == "chunk_overlap").first()
    count = kb_service.reindex_all(
        db,
        chunk_size=int(cs_row.value) if cs_row else settings.CHUNK_SIZE,
        chunk_overlap=int(co_row.value) if co_row else settings.CHUNK_OVERLAP,
    )
    return {"ok": True, "reindexed_documents": count, "stats": kb_service.get_stats()}
