"""AI orchestration layer combining prompt templates, sanitization, RAG, and Gemini."""

import json
from typing import Optional

from sqlalchemy.orm import Session

from backend.ai import prompts
from backend.ai.gemini_client import GeminiClient
from backend.config import settings
from backend.models import ActivityLog, AIResponse, ReviewLog, Ticket, TicketAnalysis
from backend.schemas import (
    PriorityClassificationOutput,
    QualityEvaluationOutput,
    SentimentAnalysisOutput,
    SupportResponseOutput,
    TicketAnalysisOutput,
)
from backend.utils.sanitizer import detect_prompt_injection, wrap_untrusted_ticket


def _get_runtime_model(db: Optional[Session] = None) -> str:
    if db is not None:
        from backend.models import AppSetting

        row = db.query(AppSetting).filter(AppSetting.key == "gemini_model").first()
        if row and row.value.strip():
            return row.value.strip()
    return settings.GEMINI_MODEL


def analyze_ticket_with_gemini(db: Session, ticket: Ticket, actor: str = "AI Copilot") -> TicketAnalysis:
    """Run structured ticket analysis via Gemini and store in SQLite."""
    flagged, reasons = detect_prompt_injection(f"{ticket.subject}\n{ticket.description}")
    if flagged and not ticket.injection_flagged:
        ticket.injection_flagged = True
        ticket.injection_notes = "; ".join(reasons)
        db.commit()

    client = GeminiClient(model_name=_get_runtime_model(db))
    user_prompt = prompts.build_ticket_analysis_user_prompt(
        customer_name=ticket.customer_name,
        subject=ticket.subject,
        description=ticket.description,
        agent_category=ticket.category,
        agent_priority=ticket.priority,
        injection_flagged=flagged or ticket.injection_flagged,
    )

    result, meta = client.generate_structured(
        system_prompt=prompts.TICKET_ANALYSIS_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        schema=TicketAnalysisOutput,
        temperature=0.1,
    )

    analysis = TicketAnalysis(
        ticket_id=ticket.id,
        customer_intent=result.customer_intent,
        main_issue=result.main_issue,
        suggested_category=result.category,
        sentiment=result.sentiment,
        sentiment_reason=result.sentiment_reason,
        suggested_priority=result.priority,
        priority_reason=result.priority_reason,
        keywords_json=json.dumps(result.keywords),
        required_action=result.required_action,
        missing_information_json=json.dumps(result.missing_information),
        escalation_required=result.escalation_required or ticket.injection_flagged,
        escalation_reason=result.escalation_reason
        or (f"Security flag: {ticket.injection_notes}" if ticket.injection_flagged else ""),
        model_name=meta["model_name"],
        generation_time_ms=meta["generation_time_ms"],
        raw_json=meta["raw_json"],
    )
    db.add(analysis)
    db.add(
        ActivityLog(
            event_type="ai_analyzed",
            title=f"AI analyzed {ticket.ticket_code}",
            description=f"Sentiment: {result.sentiment} | Priority: {result.priority} | Category: {result.category}",
            actor=actor,
            ticket_id=ticket.id,
        )
    )
    if analysis.escalation_required:
        ticket.status = "Escalated"
    db.commit()
    db.refresh(analysis)
    return analysis


def analyze_sentiment_standalone(subject: str, description: str, db: Optional[Session] = None) -> tuple[SentimentAnalysisOutput, dict]:
    client = GeminiClient(model_name=_get_runtime_model(db))
    user_prompt = wrap_untrusted_ticket(subject, description)
    return client.generate_structured(
        system_prompt=prompts.SENTIMENT_ANALYSIS_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        schema=SentimentAnalysisOutput,
        temperature=0.1,
    )


def classify_priority_standalone(subject: str, description: str, db: Optional[Session] = None) -> tuple[PriorityClassificationOutput, dict]:
    client = GeminiClient(model_name=_get_runtime_model(db))
    user_prompt = wrap_untrusted_ticket(subject, description)
    return client.generate_structured(
        system_prompt=prompts.PRIORITY_CLASSIFICATION_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        schema=PriorityClassificationOutput,
        temperature=0.1,
    )


def generate_grounded_response(
    db: Session,
    ticket: Ticket,
    *,
    kb_service,
    top_k: int | None = None,
    tone_override: str | None = None,
    agent_instructions: str | None = None,
    auto_analyze: bool = True,
    actor: str = "AI Copilot",
) -> AIResponse:
    """Retrieve KB context, optionally analyze ticket, and draft a review-ready reply."""
    # Ensure we have an analysis record for context
    latest_analysis = ticket.analyses[0] if ticket.analyses else None
    if auto_analyze and latest_analysis is None:
        latest_analysis = analyze_ticket_with_gemini(db, ticket, actor=actor)

    # Read runtime RAG settings
    from backend.models import AppSetting

    def _setting(key: str, default):
        row = db.query(AppSetting).filter(AppSetting.key == key).first()
        return row.value if row else default

    resolved_top_k = top_k or int(_setting("rag_top_k", settings.RAG_TOP_K))
    min_sim = float(_setting("rag_min_similarity", settings.RAG_MIN_SIMILARITY))
    default_tone = tone_override or str(_setting("default_tone", ""))

    # Construct retrieval query using ticket content + AI keywords if available
    query_parts = [ticket.subject, ticket.description]
    if latest_analysis:
        try:
            kws = json.loads(latest_analysis.keywords_json or "[]")
            if kws:
                query_parts.append(" ".join(kws))
        except json.JSONDecodeError:
            pass
    rag_query = "\n".join(query_parts)

    retrieved_chunks = kb_service.search(rag_query, top_k=resolved_top_k)
    relevant_chunks = [c for c in retrieved_chunks if c.get("similarity", 0.0) >= min_sim]
    has_sufficient_kb = len(relevant_chunks) > 0

    # Build grounded context block
    context_blocks = []
    for idx, ch in enumerate(retrieved_chunks, start=1):
        relevance_tag = "HIGH/RELEVANT" if ch["similarity"] >= min_sim else "LOW SIMILARITY"
        context_blocks.append(
            f"[Source {idx}] File: {ch['filename']} | Title: {ch['title']} | Similarity: {ch['similarity']:.2f} ({relevance_tag})\n"
            f"{ch['text']}"
        )
    kb_context = "\n\n---\n\n".join(context_blocks)

    if latest_analysis:
        analysis_summary = (
            f"Intent: {latest_analysis.customer_intent}\n"
            f"Main Issue: {latest_analysis.main_issue}\n"
            f"Category: {latest_analysis.suggested_category}\n"
            f"Sentiment: {latest_analysis.sentiment} ({latest_analysis.sentiment_reason or 'n/a'})\n"
            f"Priority: {latest_analysis.suggested_priority} ({latest_analysis.priority_reason or 'n/a'})\n"
            f"Required Action: {latest_analysis.required_action}\n"
            f"Missing Info: {latest_analysis.missing_information_json}\n"
            f"Escalation Required: {latest_analysis.escalation_required} ({latest_analysis.escalation_reason or 'none'})"
        )
    else:
        analysis_summary = (
            f"Category: {ticket.category}\nPriority: {ticket.priority}\nNo separate analysis run yet."
        )

    client = GeminiClient(model_name=_get_runtime_model(db))
    user_prompt = prompts.build_response_generation_user_prompt(
        customer_name=ticket.customer_name,
        subject=ticket.subject,
        description=ticket.description,
        analysis_summary=analysis_summary,
        kb_context=kb_context,
        has_sufficient_kb=has_sufficient_kb,
        tone_override=default_tone or None,
        agent_instructions=agent_instructions,
        injection_flagged=ticket.injection_flagged,
    )

    draft, meta = client.generate_structured(
        system_prompt=prompts.RESPONSE_GENERATION_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        schema=SupportResponseOutput,
        temperature=0.25,
    )

    # Enforce backend safety guardrails even if model is overly confident
    kb_grounded = draft.kb_grounded and has_sufficient_kb
    uncertainty_flag = draft.uncertainty_flag or (not has_sufficient_kb)
    escalation_required = draft.escalation_required or ticket.injection_flagged or (not has_sufficient_kb)
    confidence_level = draft.confidence_level
    if not has_sufficient_kb and confidence_level == "High":
        confidence_level = "Low"

    existing_count = db.query(AIResponse).filter(AIResponse.ticket_id == ticket.id).count()

    ai_resp = AIResponse(
        ticket_id=ticket.id,
        analysis_id=latest_analysis.id if latest_analysis else None,
        version=existing_count + 1,
        generated_text=draft.response_body,
        edited_text=None,
        final_text=draft.response_body,
        subject_line=draft.subject_line,
        tone=draft.tone,
        confidence_level=confidence_level,
        kb_grounded=kb_grounded,
        uncertainty_flag=uncertainty_flag,
        escalation_required=escalation_required,
        escalation_notes=draft.escalation_notes
        or (f"Prompt-injection flag: {ticket.injection_notes}" if ticket.injection_flagged else ""),
        sources_json=json.dumps(retrieved_chunks, ensure_ascii=False),
        model_name=meta["model_name"],
        generation_time_ms=meta["generation_time_ms"],
        review_status="Pending Review",  # ALWAYS Pending Review — never auto-sent!
        ready_to_send=False,
    )
    db.add(ai_resp)
    db.flush()

    db.add(
        ReviewLog(
            response_id=ai_resp.id,
            ticket_id=ticket.id,
            action="Generated",
            previous_status=None,
            new_status="Pending Review",
            reviewer_name=actor,
            comments=f"Draft v{ai_resp.version} generated ({meta['generation_time_ms']} ms). Mandatory human review required.",
        )
    )
    ticket.status = "Escalated" if escalation_required else "Pending Review"
    db.add(
        ActivityLog(
            event_type="response_generated",
            title=f"AI draft v{ai_resp.version} created for {ticket.ticket_code}",
            description=f"Confidence: {confidence_level} | Grounded: {'Yes' if kb_grounded else 'Low'} | Pending Human Review",
            actor=actor,
            ticket_id=ticket.id,
        )
    )
    db.commit()
    db.refresh(ai_resp)
    return ai_resp


def evaluate_draft_with_gemini(
    *,
    query: str,
    kb_context: str,
    generated_response: str,
    expected_behavior: str,
    db: Optional[Session] = None,
) -> tuple[QualityEvaluationOutput, dict]:
    client = GeminiClient(model_name=_get_runtime_model(db))
    user_prompt = (
        f"Customer Query:\n{query}\n\n"
        f"Retrieved Approved Knowledge Context:\n{kb_context or 'None / No relevant document.'}\n\n"
        f"Expected Behavior / Ground Truth:\n{expected_behavior}\n\n"
        f"AI-Generated Draft Response:\n{generated_response}\n\n"
        "Evaluate strictly according to the rubric and output valid JSON only."
    )
    return client.generate_structured(
        system_prompt=prompts.QUALITY_EVAL_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        schema=QualityEvaluationOutput,
        temperature=0.0,
    )
