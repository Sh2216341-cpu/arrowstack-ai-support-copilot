"""Knowledge Base ingestion, chunking, Sentence-Transformers embeddings & vector store.

Uses ChromaDB PersistentClient as the primary vector store. On Python versions
where a transitive ChromaDB wheel (e.g., onnxruntime) is unavailable (like
brand-new Python 3.15), transparently falls back to a local persistent NumPy +
SQLite vector store using the exact same `all-MiniLM-L6-v2` embeddings.
"""

import hashlib
import json
import sqlite3
import threading
from pathlib import Path
from typing import Optional

import numpy as np
from pypdf import PdfReader
from sqlalchemy.orm import Session

from backend.config import settings
from backend.models import ActivityLog, KBDocument

COLLECTION_NAME = "arrowstack_approved_kb"


def extract_text_from_file(file_path: Path, file_type: str) -> str:
    """Extract clean text from a .pdf or .txt document."""
    ft = file_type.lower().lstrip(".")
    if ft == "txt":
        return file_path.read_text(encoding="utf-8", errors="ignore").strip()
    if ft == "pdf":
        reader = PdfReader(str(file_path))
        if reader.is_encrypted:
            raise ValueError("Password-protected PDFs cannot be extracted. Please upload an unlocked PDF.")
        pages = []
        for idx, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            if text:
                pages.append(f"[Page {idx}]\n{text}")
        full_text = "\n\n".join(pages).strip()
        if not full_text:
            raise ValueError("No embedded text found in PDF (it may be scanned/image-only).")
        return full_text
    raise ValueError(f"Unsupported file type: {file_type}")


def chunk_text(text: str, chunk_size: int | None = None, overlap: int | None = None) -> list[str]:
    """Split text into overlapping semantic chunks preferring paragraph/sentence boundaries."""
    size = max(200, chunk_size or settings.CHUNK_SIZE)
    ov = max(0, min(overlap if overlap is not None else settings.CHUNK_OVERLAP, size // 2))
    cleaned = "\n".join(line.rstrip() for line in text.splitlines()).strip()
    if not cleaned:
        return []
    if len(cleaned) <= size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    total = len(cleaned)
    while start < total:
        end = min(start + size, total)
        if end < total:
            # Prefer paragraph, newline, or sentence break in last 30% of chunk
            window_start = start + int(size * 0.65)
            split_pos = -1
            for sep in ("\n\n", "\n", ". ", "? ", "! ", " "):
                pos = cleaned.rfind(sep, window_start, end)
                if pos != -1:
                    split_pos = pos + len(sep)
                    break
            if split_pos > start:
                end = split_pos
        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= total:
            break
        start = max(end - ov, start + 1)
    return chunks


class _LocalSQLiteVectorStore:
    """Persistent cosine-similarity vector store backed by SQLite + NumPy.

    Used automatically only if ChromaDB cannot be imported in the active runtime.
    """

    def __init__(self, db_dir: Path):
        db_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = db_dir / "local_vectors.sqlite"
        self._lock = threading.Lock()
        self._init()

    def _conn(self):
        return sqlite3.connect(str(self.db_path))

    def _init(self):
        with self._lock, self._conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS kb_vectors (
                    id TEXT PRIMARY KEY,
                    doc_id INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    embedding BLOB NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_kb_vectors_doc_id ON kb_vectors(doc_id)")
            conn.commit()

    def upsert(self, ids: list[str], documents: list[str], metadatas: list[dict], embeddings: list[list[float]]):
        with self._lock, self._conn() as conn:
            rows = []
            for cid, doc, meta, emb in zip(ids, documents, metadatas, embeddings):
                arr = np.asarray(emb, dtype=np.float32)
                rows.append((cid, int(meta["doc_id"]), doc, json.dumps(meta), arr.tobytes()))
            conn.executemany(
                "INSERT OR REPLACE INTO kb_vectors (id, doc_id, text, metadata_json, embedding) VALUES (?, ?, ?, ?, ?)",
                rows,
            )
            conn.commit()

    def delete_by_doc_id(self, doc_id: int):
        with self._lock, self._conn() as conn:
            conn.execute("DELETE FROM kb_vectors WHERE doc_id = ?", (int(doc_id),))
            conn.commit()

    def get_by_doc_id(self, doc_id: int) -> list[dict]:
        with self._lock, self._conn() as conn:
            cur = conn.execute(
                "SELECT id, text, metadata_json FROM kb_vectors WHERE doc_id = ? ORDER BY id",
                (int(doc_id),),
            )
            return [{"id": r[0], "text": r[1], "metadata": json.loads(r[2])} for r in cur.fetchall()]

    def count(self) -> int:
        with self._lock, self._conn() as conn:
            cur = conn.execute("SELECT COUNT(*) FROM kb_vectors")
            return int(cur.fetchone()[0])

    def query(self, query_embedding: list[float], top_k: int = 4) -> list[dict]:
        with self._lock, self._conn() as conn:
            cur = conn.execute("SELECT id, text, metadata_json, embedding FROM kb_vectors")
            rows = cur.fetchall()
        if not rows:
            return []
        q = np.asarray(query_embedding, dtype=np.float32)
        q_norm = np.linalg.norm(q) or 1.0
        scored = []
        for cid, text, meta_json, blob in rows:
            vec = np.frombuffer(blob, dtype=np.float32)
            denom = (np.linalg.norm(vec) or 1.0) * q_norm
            sim = float(np.dot(vec, q) / denom)
            meta = json.loads(meta_json)
            scored.append(
                {
                    "chunk_id": cid,
                    "doc_id": meta.get("doc_id"),
                    "filename": meta.get("filename", "unknown"),
                    "title": meta.get("title", "Untitled"),
                    "category": meta.get("category", "General"),
                    "chunk_index": meta.get("chunk_index", 0),
                    "text": text,
                    "similarity": round(max(0.0, min(1.0, sim)), 4),
                }
            )
        scored.sort(key=lambda x: x["similarity"], reverse=True)
        return scored[:top_k]


class KnowledgeBaseService:
    """High-level RAG Knowledge Base manager."""

    def __init__(self):
        self._embedder = None
        self._embedder_lock = threading.Lock()
        self._chroma_collection = None
        self._local_store = None
        self.backend_name = "uninitialized"
        self.embedding_backend = "uninitialized"
        self._init_vector_store()

    def _init_vector_store(self):
        if settings.USE_LIGHTWEIGHT_EMBEDDINGS:
            self._local_store = _LocalSQLiteVectorStore(settings.CHROMA_DB_PATH)
            self.backend_name = "SQLite-TFIDF Vector Store (Lite)"
            self.embedding_backend = "TF-IDF Cosine (Render Lite)"
            self._embedder = False
            return
        try:
            import chromadb

            client = chromadb.PersistentClient(path=str(settings.CHROMA_DB_PATH))
            self._chroma_collection = client.get_or_create_collection(
                name=COLLECTION_NAME,
                metadata={"hnsw:space": "cosine"},
            )
            self.backend_name = "ChromaDB"
        except Exception:
            self._local_store = _LocalSQLiteVectorStore(settings.CHROMA_DB_PATH)
            self.backend_name = "SQLite-NumPy Vector Store (ChromaDB fallback)"

    def _get_embedder(self):
        if self._embedder is None:
            with self._embedder_lock:
                if self._embedder is None:
                    if settings.USE_LIGHTWEIGHT_EMBEDDINGS:
                        self._embedder = False
                        self.embedding_backend = "TF-IDF Cosine (Render Lite)"
                        return None
                    try:
                        from sentence_transformers import SentenceTransformer

                        self._embedder = SentenceTransformer(
                            settings.EMBEDDING_MODEL,
                            local_files_only=True,
                        )
                        self.embedding_backend = f"SentenceTransformers ({settings.EMBEDDING_MODEL})"
                    except Exception:
                        try:
                            from sentence_transformers import SentenceTransformer

                            self._embedder = SentenceTransformer(settings.EMBEDDING_MODEL)
                            self.embedding_backend = f"SentenceTransformers ({settings.EMBEDDING_MODEL})"
                        except Exception:
                            self._embedder = False
                            self.embedding_backend = "TF-IDF Cosine (Fallback)"
        return self._embedder if self._embedder is not False else None

    def _tfidf_search(self, query: str, top_k: int) -> list[dict]:
        """Lightweight real vector cosine retrieval using TF-IDF (for low-RAM cloud tiers)."""
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity

        with self._local_store._lock, self._local_store._conn() as conn:
            cur = conn.execute("SELECT id, text, metadata_json FROM kb_vectors")
            rows = cur.fetchall()
        if not rows:
            return []
        corpus = [r[1] for r in rows]
        vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), max_features=8000)
        matrix = vec.fit_transform(corpus + [query])
        sims = cosine_similarity(matrix[-1], matrix[:-1]).flatten()
        scored = []
        for (cid, text, meta_json), sim in zip(rows, sims):
            meta = json.loads(meta_json)
            scored.append(
                {
                    "chunk_id": cid,
                    "doc_id": meta.get("doc_id"),
                    "filename": meta.get("filename", "unknown"),
                    "title": meta.get("title", "Untitled"),
                    "category": meta.get("category", "General"),
                    "chunk_index": meta.get("chunk_index", 0),
                    "text": text,
                    "similarity": round(max(0.0, min(1.0, float(sim))), 4),
                }
            )
        scored.sort(key=lambda x: x["similarity"], reverse=True)
        return scored[:top_k]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._get_embedder()
        if model is None:
            # Store zero-length placeholder bytes; TF-IDF computes vectors dynamically
            return [[0.0] for _ in texts]
        vectors = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return [v.tolist() for v in vectors]

    def get_stats(self) -> dict:
        chunk_count = (
            self._chroma_collection.count()
            if self._chroma_collection is not None
            else self._local_store.count()
        )
        active_emb = (
            "TF-IDF Cosine (Render Lite)"
            if settings.USE_LIGHTWEIGHT_EMBEDDINGS
            else settings.EMBEDDING_MODEL
        )
        return {
            "vector_backend": self.backend_name,
            "embedding_model": active_emb,
            "total_chunks": chunk_count,
            "collection_name": COLLECTION_NAME,
        }

    def index_document(
        self,
        db: Session,
        *,
        file_path: Path,
        filename: str,
        title: Optional[str] = None,
        category: str = "General",
        file_type: str = "txt",
        is_sample: bool = False,
        uploaded_by: str = "System",
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
    ) -> KBDocument:
        raw_bytes = file_path.read_bytes()
        content_hash = hashlib.sha256(raw_bytes).hexdigest()

        # Deduplicate exact sample docs cleanly
        existing = db.query(KBDocument).filter(KBDocument.content_hash == content_hash).first()
        if existing and is_sample:
            return existing

        text = extract_text_from_file(file_path, file_type)
        chunks = chunk_text(text, chunk_size=chunk_size, overlap=chunk_overlap)
        if not chunks:
            raise ValueError("Document yielded zero text chunks after extraction.")

        doc_title = (title or Path(filename).stem.replace("_", " ").replace("-", " ").title()).strip()
        kb_doc = KBDocument(
            filename=filename,
            stored_path=str(file_path),
            title=doc_title,
            category=category,
            file_type=file_type.lower().lstrip("."),
            file_size_bytes=len(raw_bytes),
            content_hash=content_hash,
            chunk_count=len(chunks),
            char_count=len(text),
            status="Indexed",
            is_sample=is_sample,
            uploaded_by=uploaded_by,
        )
        db.add(kb_doc)
        db.flush()

        embeddings = self.embed_texts(chunks)
        ids = [f"doc_{kb_doc.id}_chunk_{i}" for i in range(len(chunks))]
        metadatas = [
            {
                "doc_id": kb_doc.id,
                "filename": filename,
                "title": doc_title,
                "category": category,
                "chunk_index": i,
            }
            for i in range(len(chunks))
        ]

        if self._chroma_collection is not None:
            self._chroma_collection.upsert(
                ids=ids, documents=chunks, metadatas=metadatas, embeddings=embeddings
            )
        else:
            self._local_store.upsert(ids, chunks, metadatas, embeddings)

        if not is_sample:
            db.add(
                ActivityLog(
                    event_type="kb_uploaded",
                    title=f"Indexed KB document: {filename}",
                    description=f"{len(chunks)} chunks embedded ({len(text):,} chars)",
                    actor=uploaded_by,
                )
            )
        db.commit()
        db.refresh(kb_doc)
        return kb_doc

    def get_document_chunks(self, doc_id: int) -> list[dict]:
        if self._chroma_collection is not None:
            res = self._chroma_collection.get(where={"doc_id": doc_id}, include=["documents", "metadatas"])
            out = []
            for cid, doc, meta in zip(res.get("ids", []), res.get("documents", []), res.get("metadatas", [])):
                out.append({"id": cid, "text": doc, "metadata": meta})
            return sorted(out, key=lambda x: x["metadata"].get("chunk_index", 0))
        return self._local_store.get_by_doc_id(doc_id)

    def delete_document(self, db: Session, kb_doc: KBDocument) -> None:
        if self._chroma_collection is not None:
            self._chroma_collection.delete(where={"doc_id": kb_doc.id})
        else:
            self._local_store.delete_by_doc_id(kb_doc.id)

        # Delete stored upload file if inside UPLOAD_DIR
        try:
            p = Path(kb_doc.stored_path).resolve()
            if settings.UPLOAD_DIR.resolve() in p.parents and p.exists():
                p.unlink()
        except Exception:
            pass

        db.delete(kb_doc)
        db.commit()

    def search(self, query: str, top_k: int | None = None) -> list[dict]:
        k = top_k or settings.RAG_TOP_K
        if not query or not query.strip():
            return []
        if self.get_stats()["total_chunks"] == 0:
            return []
        if self._get_embedder() is None and self._local_store is not None:
            return self._tfidf_search(query.strip(), top_k=k)
        q_emb = self.embed_texts([query.strip()])[0]

        if self._chroma_collection is not None:
            res = self._chroma_collection.query(
                query_embeddings=[q_emb],
                n_results=min(k, self._chroma_collection.count()),
                include=["documents", "metadatas", "distances"],
            )
            results = []
            ids = (res.get("ids") or [[]])[0]
            docs = (res.get("documents") or [[]])[0]
            metas = (res.get("metadatas") or [[]])[0]
            dists = (res.get("distances") or [[]])[0]
            for cid, doc, meta, dist in zip(ids, docs, metas, dists):
                sim = max(0.0, min(1.0, 1.0 - float(dist)))
                results.append(
                    {
                        "chunk_id": cid,
                        "doc_id": meta.get("doc_id"),
                        "filename": meta.get("filename", "unknown"),
                        "title": meta.get("title", "Untitled"),
                        "category": meta.get("category", "General"),
                        "chunk_index": meta.get("chunk_index", 0),
                        "text": doc,
                        "similarity": round(sim, 4),
                    }
                )
            return results

        return self._local_store.query(q_emb, top_k=k)

    def seed_sample_documents(self, db: Session) -> int:
        sample_dir = settings.SAMPLE_DOCS_DIR
        if not sample_dir.exists():
            return 0
        count = 0
        category_map = {
            "billing": "Billing & Payments",
            "account": "Account Issues",
            "technical": "Technical Support",
            "product": "Product Information",
            "sla": "General Enquiries",
            "api": "Technical Support",
        }
        for path in sorted(sample_dir.iterdir()):
            if path.suffix.lower() not in {".txt", ".pdf"}:
                continue
            existing = db.query(KBDocument).filter(KBDocument.filename == path.name).first()
            if existing and self.get_document_chunks(existing.id):
                continue
            if existing and not self.get_document_chunks(existing.id):
                db.delete(existing)
                db.commit()
            lower_name = path.name.lower()
            cat = "General Enquiries"
            for key, label in category_map.items():
                if key in lower_name:
                    cat = label
                    break
            self.index_document(
                db,
                file_path=path,
                filename=path.name,
                category=cat,
                file_type=path.suffix.lstrip("."),
                is_sample=True,
                uploaded_by="System Seed",
            )
            count += 1
        return count

    def reindex_all(self, db: Session, chunk_size: int | None = None, chunk_overlap: int | None = None) -> int:
        docs = db.query(KBDocument).all()
        reindexed = 0
        for doc in docs:
            path = Path(doc.stored_path)
            if not path.exists():
                continue
            if self._chroma_collection is not None:
                self._chroma_collection.delete(where={"doc_id": doc.id})
            else:
                self._local_store.delete_by_doc_id(doc.id)
            text = extract_text_from_file(path, doc.file_type)
            chunks = chunk_text(text, chunk_size=chunk_size, overlap=chunk_overlap)
            if not chunks:
                continue
            embeddings = self.embed_texts(chunks)
            ids = [f"doc_{doc.id}_chunk_{i}" for i in range(len(chunks))]
            metadatas = [
                {
                    "doc_id": doc.id,
                    "filename": doc.filename,
                    "title": doc.title,
                    "category": doc.category,
                    "chunk_index": i,
                }
                for i in range(len(chunks))
            ]
            if self._chroma_collection is not None:
                self._chroma_collection.upsert(ids=ids, documents=chunks, metadatas=metadatas, embeddings=embeddings)
            else:
                self._local_store.upsert(ids, chunks, metadatas, embeddings)
            doc.chunk_count = len(chunks)
            doc.char_count = len(text)
            reindexed += 1
        db.commit()
        return reindexed


kb_service = KnowledgeBaseService()
