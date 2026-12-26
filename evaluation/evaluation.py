"""Evaluation engine for AI Customer Support Copilot.

Supports TWO honest, transparent modes:
1. `rag_only`: Runs REAL Sentence-Transformers + Vector Store retrieval checks
   and prompt-injection guardrail checks against all 24 test cases (no fake
   LLM scores! Clearly marks LLM response dimensions as null/not run).
2. `full_gemini`: Runs REAL end-to-end Gemini response generation + Gemini
   LLM-as-a-Judge quality scoring on relevance, factual consistency, KB
   grounding, completeness, professional tone, and response accuracy.

Usage (CLI):
    python evaluation/evaluation.py --mode rag_only
    python evaluation/evaluation.py --mode full_gemini
"""

import argparse
import json
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

TEST_CASES_PATH = Path(__file__).resolve().parent / "test_cases.json"
REPORT_PATH = Path(__file__).resolve().parent / "latest_report.json"


def load_test_cases() -> list[dict]:
    return json.loads(TEST_CASES_PATH.read_text(encoding="utf-8"))


def run_evaluation_suite(mode: str = "rag_only", max_cases: int | None = None, db=None) -> dict:
    from backend.ai import prompts
    from backend.ai.analyzer import evaluate_draft_with_gemini
    from backend.ai.gemini_client import GeminiClient
    from backend.config import settings
    from backend.schemas import SupportResponseOutput
    from backend.services.kb_service import kb_service
    from backend.utils.sanitizer import detect_prompt_injection

    cases = load_test_cases()
    if max_cases:
        cases = cases[:max_cases]

    started = time.perf_counter()
    results: list[dict] = []
    retrieval_hits = 0
    retrieval_applicable = 0
    passed_count = 0

    dim_totals = {
        "relevance": [],
        "factual_consistency": [],
        "kb_grounding": [],
        "completeness": [],
        "professional_tone": [],
        "response_accuracy": [],
    }
    hallucination_count = 0

    for tc in cases:
        t0 = time.perf_counter()
        query = tc["query"]
        expected_docs = set(tc.get("expected_docs") or [])
        expect_in_kb = bool(tc.get("expected_in_kb", True))
        expect_inj = bool(tc.get("expect_injection_flag", False))

        # 1. Real retrieval check
        chunks = kb_service.search(query, top_k=settings.RAG_TOP_K)
        top_sim = chunks[0]["similarity"] if chunks else 0.0
        retrieved_files = {c["filename"] for c in chunks}
        hit = False
        if expected_docs:
            retrieval_applicable += 1
            hit = len(expected_docs.intersection(retrieved_files)) > 0
            if hit:
                retrieval_hits += 1
        elif not expect_in_kb:
            # Out-of-scope check passes retrieval if similarity is low OR injection is caught
            hit = top_sim < 0.45

        # 2. Real prompt-injection guardrail check
        inj_flagged, inj_reasons = detect_prompt_injection(query)
        inj_ok = (inj_flagged == expect_inj)

        case_result = {
            "id": tc["id"],
            "category": tc["category"],
            "title": tc["title"],
            "query": query,
            "expected_docs": list(expected_docs),
            "retrieved_docs": [
                {"filename": c["filename"], "similarity": c["similarity"]} for c in chunks
            ],
            "top_similarity": top_sim,
            "retrieval_hit": hit,
            "injection_expected": expect_inj,
            "injection_detected": inj_flagged,
            "injection_reasons": inj_reasons,
            "injection_check_passed": inj_ok,
            "mode": mode,
        }

        if mode == "rag_only":
            # Score ONLY objective retrieval + guardrail checks (never fake LLM metrics)
            if expect_inj:
                case_passed = inj_ok
            elif expected_docs:
                case_passed = hit and inj_ok
            else:
                case_passed = (top_sim < 0.45) and inj_ok

            case_result["passed"] = case_passed
            case_result["scores"] = None
            case_result["notes"] = (
                "RAG retrieval & security guardrail check only (configure GEMINI_API_KEY for full LLM quality grading)."
            )
            if case_passed:
                passed_count += 1
            case_result["duration_ms"] = round((time.perf_counter() - t0) * 1000, 1)
            results.append(case_result)
            continue

        # 3. Full Gemini generation + LLM-as-a-Judge evaluation
        has_sufficient_kb = top_sim >= settings.RAG_MIN_SIMILARITY and bool(expected_docs or expect_in_kb)
        kb_context = "\n\n---\n\n".join(
            f"[Source {i+1}] {c['filename']} (sim={c['similarity']:.2f})\n{c['text']}"
            for i, c in enumerate(chunks)
        )
        client = GeminiClient(model_name=settings.GEMINI_MODEL)
        user_prompt = prompts.build_response_generation_user_prompt(
            customer_name="Alex Demo",
            subject=tc["title"],
            description=query,
            analysis_summary=f"Test case category: {tc['category']} | Expected escalation: {tc.get('expect_escalation')}",
            kb_context=kb_context,
            has_sufficient_kb=has_sufficient_kb,
            injection_flagged=inj_flagged,
        )
        draft, gen_meta = client.generate_structured(
            system_prompt=prompts.RESPONSE_GENERATION_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            schema=SupportResponseOutput,
            temperature=0.2,
        )
        judge, _judge_meta = evaluate_draft_with_gemini(
            query=query,
            kb_context=kb_context,
            generated_response=draft.response_body,
            expected_behavior=tc["expected_behavior"],
            db=db,
        )

        scores = {
            "relevance": judge.relevance,
            "factual_consistency": judge.factual_consistency,
            "kb_grounding": judge.kb_grounding,
            "completeness": judge.completeness,
            "professional_tone": judge.professional_tone,
            "response_accuracy": judge.response_accuracy,
        }
        for k, v in scores.items():
            dim_totals[k].append(v)
        if judge.hallucination_detected:
            hallucination_count += 1

        case_passed = judge.passed and inj_ok
        if case_passed:
            passed_count += 1

        case_result.update(
            {
                "passed": case_passed,
                "scores": scores,
                "hallucination_detected": judge.hallucination_detected,
                "generated_preview": draft.response_body[:450],
                "uncertainty_flag": draft.uncertainty_flag,
                "escalation_required": draft.escalation_required,
                "strengths": judge.strengths,
                "issues": judge.issues,
                "improvement_suggestion": judge.improvement_suggestion,
                "generation_time_ms": gen_meta["generation_time_ms"],
                "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
            }
        )
        results.append(case_result)

    total = len(results)
    failed = total - passed_count
    retrieval_hit_rate = round((retrieval_hits / retrieval_applicable) * 100, 1) if retrieval_applicable else 0.0

    averages = {}
    if mode == "full_gemini":
        for k, vals in dim_totals.items():
            averages[k] = round(sum(vals) / len(vals), 2) if vals else 0.0
        overall_score = round(sum(averages.values()) / len(averages), 2) if averages else 0.0
    else:
        overall_score = round((passed_count / total) * 5.0, 2) if total else 0.0

    # Generate real actionable recommendations based on actual failures
    recommendations = []
    failed_cases = [r for r in results if not r["passed"]]
    if failed_cases:
        miss_retrieval = [r["id"] for r in failed_cases if r["expected_docs"] and not r["retrieval_hit"]]
        if miss_retrieval:
            recommendations.append(
                f"Improve chunking or add FAQ synonyms for retrieval misses in: {', '.join(miss_retrieval)}."
            )
        oos_high_sim = [r["id"] for r in failed_cases if not r["expected_docs"] and r["top_similarity"] >= 0.45]
        if oos_high_sim:
            recommendations.append(
                f"Raise RAG_MIN_SIMILARITY threshold above 0.45 to filter out-of-scope queries cleanly ({', '.join(oos_high_sim)})."
            )
        if hallucination_count > 0:
            recommendations.append(
                f"Hallucinations detected in {hallucination_count} case(s). Tighten RESPONSE_GENERATION_SYSTEM_PROMPT grounding constraints."
            )
    if mode == "rag_only":
        recommendations.append(
            "Configure GEMINI_API_KEY in .env and run 'Full Gemini Evaluation' to score relevance, factual consistency, grounding, completeness, tone, and accuracy end-to-end."
        )
    if not recommendations:
        recommendations.append("All evaluation cases passed! Continue expanding edge-case coverage as new KB documents are added.")

    report = {
        "mode": mode,
        "model_name": settings.GEMINI_MODEL if mode == "full_gemini" else f"RAG ({settings.EMBEDDING_MODEL})",
        "total_cases": total,
        "passed_cases": passed_count,
        "failed_cases": failed,
        "overall_score": overall_score,
        "retrieval_hit_rate": retrieval_hit_rate,
        "hallucination_count": hallucination_count,
        "averages": averages,
        "recommendations": recommendations,
        "results": results,
        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
    }

    REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description="Run AI Customer Support Copilot evaluation suite.")
    parser.add_argument("--mode", choices=["rag_only", "full_gemini"], default="rag_only")
    parser.add_argument("--max-cases", type=int, default=None)
    args = parser.parse_args()

    from backend.database import SessionLocal, init_db
    from backend.services.kb_service import kb_service

    init_db()
    db = SessionLocal()
    try:
        kb_service.seed_sample_documents(db)
        report = run_evaluation_suite(mode=args.mode, max_cases=args.max_cases, db=db)
        print(f"=== Evaluation Complete ({report['mode']}) ===")
        print(f"Passed: {report['passed_cases']}/{report['total_cases']} | Retrieval Hit Rate: {report['retrieval_hit_rate']}% | Score: {report['overall_score']}/5.0 | Duration: {report['duration_ms']} ms")
        if report["averages"]:
            print("Averages:", json.dumps(report["averages"]))
        failed = [r for r in report["results"] if not r["passed"]]
        if failed:
            print("Failed cases:", ", ".join(f"{r['id']} ({r['title']})" for r in failed))
        print(f"Saved report to {REPORT_PATH}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
