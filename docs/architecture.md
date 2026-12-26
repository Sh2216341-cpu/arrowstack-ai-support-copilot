# System Architecture — AI Customer Support Copilot

## 1. High-Level Architecture

```text
+-------------------------------------------------------------------+
|                   Frontend (HTML5 / CSS3 / JS)                    |
|  11-Page Responsive SaaS Dashboard (Light/Dark Mode, SVG Charts)  |
+------------------------------+------------------------------------+
                               | REST API (JSON / Multipart)
                               v
+-------------------------------------------------------------------+
|                       FastAPI Backend                             |
|  routes/ (auth, dashboard, tickets, ai, kb, reviews, eval, hist)  |
|  utils/  (security, sanitizer, config, validators)                |
+-------+-------------------------+-------------------------+-------+
        |                         |                         |
        v                         v                         v
+---------------+       +-------------------+       +---------------+
| SQLite ORM    |       | RAG Pipeline      |       | Gemini AI     |
| (SQLAlchemy)  |       | SentenceTransf.   |       | google-genai  |
| tickets       |       | all-MiniLM-L6-v2  |       | Prompt Mgmt   |
| analyses      |       | + ChromaDB        |       | Pydantic JSON |
| kb_documents  |       | PersistentClient  |       | Retries       |
| responses     |       |                   |       |               |
| review_logs   |       +-------------------+       +---------------+
| eval_runs     |
+---------------+
```

## 2. Backend Module Layout

```text
backend/
├── main.py              # FastAPI app, CORS, static frontend mount, startup init
├── config.py            # Typed environment settings loader (.env)
├── database.py          # SQLAlchemy engine, SessionLocal, Base, init_db
├── models.py            # ORM models (Ticket, TicketAnalysis, KBDocument, AIResponse, ReviewLog, EvalRun, AppSetting, ActivityLog)
├── schemas.py           # Pydantic request/response & AI structured output schemas
├── routes/
│   ├── auth.py          # Demo login/logout/session verification
│   ├── dashboard.py     # Aggregate metrics, charts, recent activity
│   ├── tickets.py       # Ticket CRUD, search, filter, status updates
│   ├── ai.py            # Query analysis, response generation, regeneration
│   ├── knowledge_base.py# PDF/TXT upload, chunk preview, search test, delete, reindex
│   ├── reviews.py       # Pending queue, edit, approve, reject, mark ready-to-send
│   ├── history.py       # Full response audit trail with search/filter
│   ├── evaluation.py    # Run 24-case evaluation suite, view reports & failed cases
│   └── settings.py      # Non-secret settings, AI health check, DB seed/info
├── services/
│   ├── kb_service.py    # Extraction (PDF/TXT), chunking, embedding, ChromaDB CRUD
│   ├── ticket_service.py# Ticket creation, ID formatting, activity logging
│   ├── review_service.py# Enforces human-in-the-loop state transitions & logs
│   └── seed_service.py  # Seeds approved sample docs & synthetic demo tickets on first boot
├── ai/
│   ├── prompts.py       # Dedicated versioned prompt templates (5 templates)
│   ├── gemini_client.py # Safe google-genai wrapper, retries, JSON validation, latency tracking
│   └── analyzer.py      # Orchestrates analysis, sentiment, priority, RAG-grounded generation
└── utils/
    ├── security.py      # Session token hashing, upload validation, path traversal guard
    └── sanitizer.py     # Prompt-injection detection & untrusted-input delimiting
```

## 3. Data Flow — Ticket to Approved Reply

1. **Ticket Created:** Agent submits ticket → validated by Pydantic → stored in SQLite (`status = Open`).
2. **AI Analysis:** Backend sanitizes ticket text, flags potential prompt injection, runs structured Gemini prompt → validates JSON against `TicketAnalysisOutput` → saves to `ticket_analyses`.
3. **Knowledge Retrieval:** Query (`subject + description + keywords`) embedded with `all-MiniLM-L6-v2` → ChromaDB cosine similarity search → top-k chunks filtered by confidence threshold.
4. **AI Response Generation:** Grounded prompt combines ticket data, analysis JSON, retrieved KB chunks (with doc citations), and sentiment tone guide → Gemini returns structured draft + confidence/uncertainty/escalation fields → saved as `Pending Review` (never auto-sent).
5. **Human Review:** Agent inspects draft + citations + analysis → optionally edits text → clicks **Approve** or **Reject** with comment → logged in `review_logs` → only `Approved` responses can be marked **Ready to Send**.

## 4. Safety & Reliability Controls

- **Zero Auto-Send:** Application never transmits emails directly.
- **Prompt Injection Defense:** Delimited `<untrusted_customer_message>` blocks + regex heuristic risk flagging + explicit system instructions prohibiting secret/instruction disclosure.
- **Hallucination Control:** When top KB similarity falls below threshold or context lacks the answer, the prompt instructs Gemini to explicitly state uncertainty and set `requires_escalation = true`.
- **No Fake Fallbacks:** If `GEMINI_API_KEY` is missing, AI endpoints return HTTP `503` with setup instructions instead of fabricating fake Gemini outputs.
- **Strict JSON Validation:** Every Gemini response is parsed and validated with Pydantic schemas with automatic retry on malformed output.
