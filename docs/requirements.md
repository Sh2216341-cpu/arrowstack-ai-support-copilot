# Requirements Specification — AI Customer Support Copilot

**Organization:** Arrow Stack — Generative AI Internship (Project 2)  
**Mission:** Build a real-world, knowledge-grounded AI customer support application with mandatory human-in-the-loop control.

## 1. Functional Requirements

| ID | Module | Requirement |
|----|--------|-------------|
| FR-01 | Auth / Demo Access | Login / Demo Access gate with session token and logout (no hardcoded secrets exposed in frontend). |
| FR-02 | Dashboard | Displays total tickets, pending tickets, AI-generated responses, approved/rejected counts, avg generation time, priority distribution, and recent activity charts. |
| FR-03 | Ticket Management | Create, view, search, filter (status, category, priority), inspect details, and track ticket status across 5 categories and 4 priority levels. |
| FR-04 | AI Query Analysis | Structured JSON analysis via Google Gemini (`google-genai` SDK): customer intent, main issue, category, sentiment (`Positive`/`Neutral`/`Negative`), priority, keywords, required action, escalation flag. |
| FR-05 | Knowledge Base (RAG) | Upload `.pdf` and `.txt` approved documents, validate type/size, extract text, chunk with overlap, embed via Sentence Transformers (`all-MiniLM-L6-v2`), store in ChromaDB, retrieve top-k chunks with relevance scores. |
| FR-06 | AI Response Generation | Generate polite, accurate, policy-grounded replies using ticket details, AI analysis, retrieved KB chunks, sentiment/urgency, and explicit uncertainty handling when KB lacks info. Support regeneration and manual editing. |
| FR-07 | Human Review Workflow | Mandatory human-in-the-loop approval. States: `Pending Review`, `Approved`, `Rejected`. Agents can edit, approve, reject, add reviewer comments, and mark approved replies ready to send. Never auto-sends emails. |
| FR-08 | Response Quality Evaluation | Predefined dataset with 24 representative test cases (normal, missing info, ambiguous, negative sentiment, unsupported, out-of-scope, prompt injection). Measures relevance, factual consistency, KB grounding, completeness, professional tone, and accuracy. |
| FR-09 | Response History | Persists and displays original query, AI analysis, retrieved KB sources, generated response, edited response, review status, reviewer comments, and timestamps with search/filtering. |
| FR-10 | Settings | Configure runtime model display, RAG retrieval parameters (`top_k`, similarity threshold), KB re-indexing, theme (light/dark), and API connection status check (never exposes API keys). |

## 2. Ticket Taxonomy
- **Categories:** Technical Support, Billing & Payments, Account Issues, Product Information, General Enquiries
- **Priorities:** Low, Medium, High, Critical
- **Ticket Statuses:** Open, In Progress, Pending Review, Resolved, Escalated
- **Response States:** Pending Review, Approved, Rejected

## 3. Non-Functional & Security Requirements
- API keys stored strictly in `.env` and read server-side only.
- Prompt injection mitigation: customer text is treated as untrusted delimited data inside `<customer_ticket>` tags and never overrides system rules.
- Input validation with Pydantic schemas; upload validation (extension whitelist, MIME check, filename sanitization, max size limit).
- Graceful degradation when `GEMINI_API_KEY` is missing or invalid: all non-LLM modules work fully, and AI endpoints return clear, actionable configuration errors without fabricating fake Gemini outputs.
- Zero automatic outbound customer emails.
- Synthetic demo data only.
