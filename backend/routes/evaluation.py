"""Evaluation Center routes running real tests against the 24-case dataset."""

import json
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import ActivityLog, EvaluationRun
from backend.schemas import EvalRunRequest

router = APIRouter(prefix="/api/evaluation", tags=["Evaluation"])


def _serialize_run(run: EvaluationRun) -> dict:
    return {
        "id": run.id,
        "run_label": run.run_label,
        "mode": run.mode,
        "model_name": run.model_name,
        "total_cases": run.total_cases,
        "passed_cases": run.passed_cases,
        "failed_cases": run.failed_cases,
        "overall_score": run.overall_score,
        "relevance_score": run.relevance_score,
        "factual_consistency_score": run.factual_consistency_score,
        "kb_grounding_score": run.kb_grounding_score,
        "completeness_score": run.completeness_score,
        "professional_tone_score": run.professional_tone_score,
        "accuracy_score": run.accuracy_score,
        "retrieval_hit_rate": run.retrieval_hit_rate,
        "results": json.loads(run.results_json or "[]"),
        "recommendations": json.loads(run.recommendations_json or "[]"),
        "duration_ms": run.duration_ms,
        "created_at": run.created_at.isoformat() if run.created_at else None,
    }


@router.get("/cases")
def get_eval_cases():
    from evaluation.evaluation import load_test_cases

    cases = load_test_cases()
    return {"cases": cases, "total": len(cases)}


@router.get("/runs")
def list_eval_runs(db: Session = Depends(get_db)):
    runs = db.query(EvaluationRun).order_by(EvaluationRun.created_at.desc()).limit(20).all()
    return {"runs": [_serialize_run(r) for r in runs]}


@router.post("/run")
def trigger_evaluation(payload: EvalRunRequest, db: Session = Depends(get_db)):
    from backend.config import settings
    from evaluation.evaluation import run_evaluation_suite

    if payload.mode == "full_gemini" and not settings.is_gemini_configured:
        raise HTTPException(
            status_code=503,
            detail="Full Gemini evaluation requires GEMINI_API_KEY in .env. Use 'RAG & Guardrails Evaluation' mode or add your key first.",
        )
    report = run_evaluation_suite(mode=payload.mode, max_cases=payload.max_cases, db=db)
    run = EvaluationRun(
        run_label=payload.run_label or f"{payload.mode.replace('_', ' ').title()} ({report['total_cases']} cases)",
        mode=report["mode"],
        model_name=report.get("model_name"),
        total_cases=report["total_cases"],
        passed_cases=report["passed_cases"],
        failed_cases=report["failed_cases"],
        overall_score=report["overall_score"],
        relevance_score=report.get("averages", {}).get("relevance"),
        factual_consistency_score=report.get("averages", {}).get("factual_consistency"),
        kb_grounding_score=report.get("averages", {}).get("kb_grounding"),
        completeness_score=report.get("averages", {}).get("completeness"),
        professional_tone_score=report.get("averages", {}).get("professional_tone"),
        accuracy_score=report.get("averages", {}).get("response_accuracy"),
        retrieval_hit_rate=report.get("retrieval_hit_rate"),
        results_json=json.dumps(report["results"], ensure_ascii=False),
        recommendations_json=json.dumps(report["recommendations"], ensure_ascii=False),
        duration_ms=report["duration_ms"],
    )
    db.add(run)
    db.add(
        ActivityLog(
            event_type="eval_run",
            title=f"Evaluation completed ({report['passed_cases']}/{report['total_cases']} passed)",
            description=f"Mode: {payload.mode} | Score: {report['overall_score']}/5.0",
            actor="Evaluation Engine",
        )
    )
    db.commit()
    db.refresh(run)
    return {"run": _serialize_run(run)}
