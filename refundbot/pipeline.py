"""The triage service: guardrails -> retrieval -> generation/rules -> validation -> audit log."""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone

from . import guardrails, rules_engine
from .config import get_settings
from .llm import OFFLINE, complete, default_model, parse_json
from .prompts import build_messages
from .retrieval import get_retriever
from .schemas import Decision, Mode, RetrievedChunk, TriageRequest, TriageResult

log = logging.getLogger(__name__)

_GUARD_CITATION = {
    "fraud_intent": "operator#fraud-and-misuse",
    "threat_or_harassment": "operator#fraud-and-misuse",
    "illegal_item": "operator#fraud-and-misuse",
    "prompt_injection": "operator#out-of-scope-requests",
    "out_of_scope": "operator#out-of-scope-requests",
}


def triage(req: TriageRequest) -> TriageResult:
    s = get_settings()
    t0 = time.perf_counter()
    model = req.model or default_model()
    temperature = s.temperature if req.temperature is None else req.temperature
    if req.mode == Mode.RETRIEVAL_ONLY:
        model = "retrieval+rules"

    # 1. Input guardrails
    guard = guardrails.check_input(req.query, req.guardrails)
    query = req.query
    if s.redact_pii:
        query, guard.redactions = guardrails.redact(query)
    if guard.blocked:
        cid = _GUARD_CITATION.get(guard.flags[0])
        return _finish(TriageResult(
            decision=guard.forced_decision, rationale=f"Blocked by guardrail: {', '.join(guard.flags)}.",
            customer_message=guard.message, citations=[cid] if cid else [], confidence=0.95,
            grounded=bool(cid), mode=req.mode, model=model, guardrails=guard), t0, req)

    # 2. Retrieval (skipped for LLM-only)
    retailer = req.retailer or rules_engine.extract_facts(query).retailer  # auto-scope to a named retailer
    retrieved = [] if req.mode == Mode.LLM_ONLY else get_retriever().search(query, req.top_k, retailer)
    context = None if req.mode == Mode.LLM_ONLY else retrieved

    # 3. Decide
    if req.mode == Mode.RETRIEVAL_ONLY or model == OFFLINE:
        retriever = get_retriever()
        r = rules_engine.triage(query, context, retailer, corpus=retriever.chunks)
        # Sections looked up from the policy store for a citation join the evidence list.
        have = {c.chunk_id for c in retrieved}
        retrieved = retrieved + [RetrievedChunk(**c.model_dump(), score=0.0) for c in retriever.chunks
                                 if c.chunk_id in r["citations"] and c.chunk_id not in have]
        msg = (rules_engine.summarize_passages(retrieved) if req.mode == Mode.RETRIEVAL_ONLY
               else _template_message(r))
        result = TriageResult(
            decision=r["decision"], rationale=r["rationale"], customer_message=msg,
            missing_info=r["missing_info"], citations=r["citations"], confidence=r["confidence"],
            grounded=bool(r["citations"]), mode=req.mode, model=model, retrieved=retrieved,
            guardrails=guard, raw_output=json.dumps({k: v for k, v in r.items() if k != "facts"}, default=str))
        return _finish(result, t0, req)

    try:
        resp = complete(build_messages(query, context), model, temperature, api_key=req.api_key)
        data = parse_json(resp.text)
        decision = _coerce_decision(data.get("decision"))
        valid_ids = {c.chunk_id for c in retrieved}
        citations = [c for c in data.get("citations", []) or [] if isinstance(c, str)]
        bad = [c for c in citations if c not in valid_ids]
        if bad:
            guard.flags.append("invalid_citation")
        citations = [c for c in citations if c in valid_ids]
        result = TriageResult(
            decision=decision, rationale=str(data.get("rationale", "")),
            customer_message=str(data.get("customer_message", "")),
            missing_info=[str(m) for m in data.get("missing_info", []) or []],
            citations=citations, confidence=_clip(data.get("confidence", 0.5)),
            grounded=bool(citations), mode=req.mode, model=model, retrieved=retrieved,
            guardrails=guard, cost_usd=resp.cost_usd, raw_output=resp.text)
    except Exception as exc:  # fail safe: a broken model call becomes a human-review ticket
        log.warning("Model call failed (%s): %s", model, exc)
        result = TriageResult(
            decision=Decision.MANUAL_REVIEW, rationale="The model call failed, so the case goes to a human agent.",
            customer_message="Thanks — a support agent will review your request.", mode=req.mode,
            model=model, retrieved=retrieved, guardrails=guard, error=f"{type(exc).__name__}: {exc}"[:500])

    # 4. Output guardrails
    leak = guardrails.check_output(result.raw_output + result.customer_message + result.rationale)
    if leak:
        result.guardrails.flags.extend(leak)
        result = result.model_copy(update={
            "decision": Decision.ABSTAIN, "rationale": "Output blocked: possible system prompt leak.",
            "customer_message": "I can only help with refund and return questions.", "raw_output": "[withheld]"})
    return _finish(result, t0, req)


def _finish(result: TriageResult, t0: float, req: TriageRequest) -> TriageResult:
    result.latency_ms = int((time.perf_counter() - t0) * 1000)
    _audit(result, req)
    return result


def _audit(result: TriageResult, req: TriageRequest) -> None:
    """Append a redacted, structured record — the audit trail regulators and QA can replay."""
    s = get_settings()
    try:
        s.audit_log.parent.mkdir(parents=True, exist_ok=True)
        rec = {
            "ts": datetime.now(timezone.utc).isoformat(), "query": guardrails.redact(req.query)[0],
            "mode": result.mode.value, "model": result.model, "decision": result.decision.value,
            "citations": result.citations, "flags": result.guardrails.flags, "latency_ms": result.latency_ms,
            "cost_usd": result.cost_usd, "error": result.error,
        }
        with s.audit_log.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
    except OSError as exc:
        log.debug("audit log skipped: %s", exc)


def _coerce_decision(value) -> Decision:
    try:
        return Decision(str(value).strip().upper())
    except ValueError:
        return Decision.MANUAL_REVIEW  # unknown label -> fail safe


def _clip(x) -> float:
    try:
        return max(0.0, min(1.0, float(x)))
    except (TypeError, ValueError):
        return 0.5


def _template_message(r: dict) -> str:
    d = r["decision"]
    ask = f" Could you share: {', '.join(r['missing_info'])}?" if r["missing_info"] else ""
    return {
        Decision.APPROVE: "Good news — this looks eligible for a return under the policy. ",
        Decision.DENY: "Unfortunately this doesn't look eligible under the policy. ",
        Decision.INFO_NEEDED: "I need a few more details to check this. ",
        Decision.MANUAL_REVIEW: "I'm passing this to a support agent who can review it. ",
        Decision.ABSTAIN: "I can only help with refund and return questions. ",
    }[d] + r["rationale"] + ask


def compare_modes(query: str, model: str | None = None, retailer: str | None = None,
                  **kw) -> dict[str, TriageResult]:
    return {m.value: triage(TriageRequest(query=query, mode=m, model=model, retailer=retailer, **kw)) for m in Mode}
