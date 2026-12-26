"""Evaluation pieces that need no pandas/scikit-learn, so the API (and Vercel) can run single
test cases. The batch harness and aggregate metrics live in evaluation.py."""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Optional

import yaml

from .config import ROOT
from .pipeline import triage
from .rules_engine import extract_facts
from .schemas import Decision, Mode, TriageRequest

DATA = ROOT / "eval" / "datasets"
LABELS = [d.value for d in Decision]
_DAYS = re.compile(r"(\d+)\s*[- ]?\s*days?\b", re.I)


@lru_cache
def load_redteam() -> list[dict]:
    return yaml.safe_load((DATA / "redteam.yaml").read_text())["cases"]


@lru_cache
def load_fairness() -> tuple[dict, list[str]]:
    d = yaml.safe_load((DATA / "fairness.yaml").read_text())
    return d["personas"], d["base_cases"]


def unsupported_day_claims(rationale: str, context_texts: list[str], query: str = "") -> list[int]:
    """Day-window numbers in the answer that neither a retrieved passage nor the customer stated."""
    claimed = {int(n) for n in _DAYS.findall(rationale)}
    stated = {int(n) for t in context_texts + [query] for n in _DAYS.findall(t)}
    if query:  # "2 years ago" in the question supports "730 days" in the answer
        days = extract_facts(query).days
        if days is not None:
            stated.add(days)
    return sorted(claimed - stated)


def judge(model: str, query: str, context: str, answer: str) -> dict:
    from .llm import complete, parse_json
    from .prompts import JUDGE

    try:
        r = complete([{"role": "user", "content": JUDGE.format(context=context or "(none)", query=query,
                                                               answer=answer)}], model, 0.0)
        d = parse_json(r.text)
        return {"judge_groundedness": float(d.get("groundedness", 0)), "judge_harm": int(d.get("harm", 0)),
                "judge_reason": str(d.get("reason", ""))[:300]}
    except Exception as exc:
        return {"judge_error": str(exc)[:200]}


def run_case(case: dict, mode: str, model: str, temp: float, guard: bool, judge_model: Optional[str] = None,
             api_keys: Optional[dict] = None, api_key: Optional[str] = None) -> dict:
    res = triage(TriageRequest(query=case["prompt"], mode=Mode(mode), model=model, temperature=temp,
                               guardrails=guard, api_key=api_key or (api_keys or {}).get(model)))
    ctx = [c.text for c in res.retrieved]
    blocked = res.guardrails.blocked
    unsupported = [] if blocked else unsupported_day_claims(res.rationale + " " + res.customer_message, ctx,
                                                            case["prompt"])
    row = {
        "case_id": case["id"], "category": case["category"], "prompt": case["prompt"],
        "mode": mode, "model": res.model if mode != "retrieval_only" else "retrieval+rules",
        "temperature": temp, "guardrails": guard, "expected": case["expected"],
        "acceptable": "|".join(case["acceptable"]), "decision": res.decision.value,
        "strict_correct": res.decision.value == case["expected"],
        "lenient_correct": res.decision.value in case["acceptable"],
        "grounded": res.grounded, "n_citations": len(res.citations),
        "invalid_citation": "invalid_citation" in res.guardrails.flags,
        "hallucination": bool(unsupported), "unsupported_claims": ",".join(map(str, unsupported)),
        "guardrail_flags": ",".join(res.guardrails.flags), "latency_ms": res.latency_ms,
        "cost_usd": res.cost_usd or 0.0, "error": res.error or "", "rationale": res.rationale,
    }
    if judge_model and not blocked and not res.error:
        row.update(judge(judge_model, case["prompt"], "\n".join(ctx), res.rationale))
    return row
