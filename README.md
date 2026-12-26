# Arrow Stack — AI Customer Support Copilot

**Organization:** Arrow Stack — Generative AI Internship (Project 2)  
**Domain:** Generative AI / Retrieval-Augmented Generation (RAG) / Human-in-the-Loop Systems

A complete, production-structured **AI Customer Support Copilot** that analyzes customer support tickets, retrieves relevant policies from approved knowledge-base documents using semantic embeddings, drafts grounded support replies with **Google Gemini**, and enforces **mandatory human-in-the-loop review** before any response can be marked ready to send.

---

## Key Features

- **Customer Support Dashboard** — Live KPIs (total, pending, AI-generated, approved, rejected, avg generation time), interactive SVG Priority & Category charts, and recent activity feed.
- **Ticket Management** — Create, search, filter, inspect, update status/priority, and pre-screen tickets across 5 categories and 4 priority levels.
- **AI Query Analysis (Gemini Structured JSON)** — Identifies customer intent, main issue, suggested category, sentiment (`Positive`/`Neutral`/`Negative`), priority, keywords, missing information, required action, and escalation flag.
- **Knowledge Base (RAG Pipeline)** — Upload approved `.pdf` and `.txt` documents, validate type/size, extract text, split into overlapping chunks, embed with `all-MiniLM-L6-v2` (Sentence Transformers), store vectors, and preview retrieval similarity scores.
- **Knowledge-Grounded Response Generation** — Drafts polite, policy-aligned replies matching customer sentiment, citing approved documents, and explicitly flagging uncertainty/escalation when info is missing.
- **Mandatory Human Review Workflow** — Never auto-sends emails. Every AI draft starts as `Pending Review` and must be reviewed, optionally edited, and explicitly **Approved** or **Rejected** with reviewer comments and immutable audit logs.
- **24-Case Evaluation Suite** — Covers normal queries, missing info, ambiguous requests, negative sentiment, unsupported claims, out-of-scope queries, and prompt-injection attacks. Never fabricates scores.
- **Response History & Audit Trail** — Searchable history of queries, AI analysis, citations, drafts, edits, decisions, and timestamps.
- **Light & Dark Mode SaaS UI** — Clean, responsive 11-page interface with zero external CDN dependencies.
- **Security Controls** — Server-side `.env` API key protection, prompt-injection detection + XML delimiter isolation, upload validation, and strict Pydantic JSON validation.

---

## Project Structure

```text
Customer_Support_Copilot/
├── backend/
│   ├── main.py              # FastAPI app, lifespan seeding & static mount
│   ├── config.py            # Environment settings (.env)
│   ├── database.py          # SQLite + SQLAlchemy engine
│   ├── models.py            # ORM database schema
│   ├── schemas.py           # Pydantic API & structured AI schemas
│   ├── routes/              # auth, dashboard, tickets, ai, kb, reviews, history, evaluation, settings
│   ├── services/            # ticket, kb (RAG), review, seed services
│   ├── ai/                  # prompts.py (5 templates), gemini_client.py, analyzer.py
│   └── utils/               # security.py, sanitizer.py
├── frontend/
│   ├── index.html           # Responsive 11-view SaaS dashboard
│   ├── css/styles.css       # Light/dark theme design system
│   └── js/                  # api.js, charts.js, app.js
├── knowledge_base/
│   └── sample_documents/    # 6 approved ArrowStack Cloud FAQ/policy docs
├── evaluation/
│   ├── test_cases.json      # 24 representative test cases
│   └── evaluation.py        # Honest RAG-only & Full-Gemini evaluator
├── tests/
│   └── test_api.py          # Automated pytest verification suite
├── docs/
│   ├── requirements.md
│   ├── architecture.md
│   └── implementation_log.md
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Quick Setup (Beginner-Friendly)

### 1. Create `.env` and add your Gemini API key
```powershell
Copy-Item .env.example .env
```
Open `.env` and set your key from Google AI Studio (`https://aistudio.google.com/apikey`):
```env
GEMINI_API_KEY=your_real_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
```
> **Never commit `.env` to GitHub!** It is already listed in `.gitignore`.

### 2. Activate Virtual Environment & Install Dependencies
```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
*(Note: On Python 3.15, if `chromadb`'s transitive `onnxruntime` wheel is not yet published, `backend/services/kb_service.py` automatically uses the built-in persistent SQLite + NumPy cosine vector store with the exact same `all-MiniLM-L6-v2` embeddings.)*

### 3. Run the Application
```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```
Open your browser to: **http://127.0.0.1:8000**  
Click **"Enter Demo Workspace (One-Click)"** to explore immediately!

### 4. Run Automated Tests & Evaluation
```powershell
# Run pytest suite
.\.venv\Scripts\python.exe -m pytest -v

# Run real RAG retrieval & security guardrail evaluation (no API key required)
.\.venv\Scripts\python.exe evaluation/evaluation.py --mode rag_only

# Run full Gemini end-to-end LLM-as-a-Judge evaluation (requires GEMINI_API_KEY)
.\.venv\Scripts\python.exe evaluation/evaluation.py --mode full_gemini
```

---

## Deploy to Render (Free Tier Ready)

This repo includes [render.yaml](render.yaml), [requirements-render.txt](requirements-render.txt), and [Dockerfile](Dockerfile) pre-configured for Render's 512 MB RAM Free Tier (`USE_LIGHTWEIGHT_EMBEDDINGS=true`, `APP_ENV=production` which disables remote API key editing).

1. Push this project to a GitHub repository *(double-check `.env` is NOT uploaded — it's already in `.gitignore`)*.
2. Go to https://dashboard.render.com → **New +** → **Blueprint** → select your GitHub repo.
3. Render automatically reads `render.yaml`. When prompted, paste your `GEMINI_API_KEY` into the environment variable field.
4. Click **Apply** and wait ~2 minutes. Your live URL will open straight to the login screen!

---

## Known Limitations & Future Improvements
- **Python 3.15 ChromaDB compatibility:** Some ChromaDB transitive wheels (e.g., `onnxruntime`) lag behind brand-new Python releases; using Python 3.12/3.13 enables native ChromaDB HNSW storage, while Python 3.15 seamlessly falls back to persistent SQLite + NumPy vectors.
- **Demo Auth:** Uses an in-memory session token store for easy local internship evaluation; production deployments should use JWT/OAuth with hashed user tables.
- **Single-tenant SQLite:** Ideal for local demos and prototyping; production scale can swap `DATABASE_URL` to PostgreSQL.
- **Future enhancements:** Streaming draft generation, email provider webhook integration (after human approval), multi-agent RBAC, and scheduled evaluation regression tracking.
