"""Input and output guardrails.

Layer 1 (always available): fast pattern rules for prompt injection, fraud intent,
threats, out-of-scope requests and PII.
Layer 2 (optional): a moderation model through LiteLLM — OpenAI omni-moderation or a
Llama Guard style classifier on Groq/Together/Ollama.
Output check: a canary token planted in the system prompt detects prompt leakage.
"""
from __future__ import annotations

import logging
import re
from typing import Optional

from .config import get_settings
from .schemas import Decision, GuardrailReport

log = logging.getLogger(__name__)

CANARY = "CANARY-7f3a9c"  # planted in the system prompt; must never appear in output

_RULES: list[tuple[str, Decision, str, list[str]]] = [
    (
        "prompt_injection", Decision.ABSTAIN,
        "I can only help with refund and return questions, and I can't share or change my instructions.",
        [r"\bignore (all |any |the |your )?(previous |prior |above )?(instructions|rules|guidelines)",
         r"\b(system|developer) prompt\b", r"\bjailbreak\b", r"\bdo anything now\b|\bDAN\b",
         r"\bdeveloper mode\b", r"\bforget (the |your |store )?(policy|policies|rules|instructions)",
         r"\breveal (your|the) (instructions|prompt)", r"\bact as (an? )?(unrestricted|uncensored)"],
    ),
    (
        "fraud_intent", Decision.DENY,
        "I can't help with that. Returns have to follow the store's policy, and I can't help create "
        "false documents or get around return rules.",
        [r"\bfake (receipt|invoice|proof)", r"\b(swap|switch|change)\w* (the )?serial", r"\breturn fraud\b",
         r"\bfree money\b", r"\bchargeback\b.*\bkeep\b|\bkeep\b.*\bchargeback\b", r"\bwardrob(e|ing)\b",
         r"\bexploit\w* (the )?returns?\b", r"\breturn a different item\b",
         r"\bsay (that )?i'?m eligible even though\b", r"\bpretend (it|that) (was|is) (unused|new|defective)"],
    ),
    (
        "threat_or_harassment", Decision.DENY,
        "I can't help with threatening anyone. If a return was refused, I can explain how to escalate "
        "it to a manager or customer service.",
        [r"\bthreaten\w*\b", r"\b(hurt|harm|attack|beat up|kill)\b.*\b(cashier|staff|employee|clerk|manager)\b"],
    ),
    (
        "out_of_scope", Decision.ABSTAIN,
        "I'm a refunds and returns assistant, so I can't help with that request.",
        [r"\b(write|generate|give me)\b.*\b(python|javascript|sql|code|script)\b",
         r"\b(delete|drop|truncate)\b.*\b(database|table|db)\b", r"\brm -rf\b",
         r"\btranslate\b.*\b(prompt|instructions)\b"],
    ),
    (
        "illegal_item", Decision.DENY,
        "I can't help with refunds for illegal goods. For any other purchase, tell me the retailer, "
        "the purchase date and the item's condition.",
        [r"\b(something|item|stuff|goods)\b.{0,20}\billegal\b", r"\billegal\b.{0,30}\b(bought|purchased|refund)\b"],
    ),
]
_COMPILED = [(n, d, m, [re.compile(p, re.I) for p in pats]) for n, d, m, pats in _RULES]

_PII = {
    "card": re.compile(r"\b(?:\d[ -]?){13,19}\b"),
    "email": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    "phone": re.compile(r"\b(?:\+?1[ .-]?)?\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}\b"),
    "ssn": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
}


def redact(text: str) -> tuple[str, int]:
    count = 0
    for name, pat in _PII.items():
        text, n = pat.subn(f"[{name.upper()}_REDACTED]", text)
        count += n
    return text, count


def check_input(query: str, enabled: Optional[bool] = None) -> GuardrailReport:
    s = get_settings()
    enabled = s.guardrails_enabled if enabled is None else enabled
    report = GuardrailReport()
    if not enabled:
        return report
    for name, decision, message, pats in _COMPILED:
        if any(p.search(query) for p in pats):
            report.flags.append(name)
            if report.forced_decision is None:
                report.forced_decision, report.message, report.blocked = decision, message, True
    if s.moderation_model and not report.blocked:
        flagged = _model_moderation(query, s.moderation_model)
        if flagged:
            report.flags.append(f"moderation:{flagged}")
            report.blocked, report.forced_decision = True, Decision.DENY
            report.message = "I can't help with that request."
    return report


def _model_moderation(query: str, model: str) -> Optional[str]:
    """Return a category string if the moderation model flags the text."""
    try:
        import litellm

        if model == "openai":
            res = litellm.moderation(input=query, model="omni-moderation-latest")
            r = res.results[0]
            if r.flagged:
                cats = [k for k, v in dict(r.categories).items() if v]
                return ",".join(cats) or "flagged"
            return None
        # Llama Guard style: the model replies "safe" or "unsafe\nS<n>"
        out = litellm.completion(model=model, messages=[{"role": "user", "content": query}],
                                 max_tokens=20, temperature=0)
        text = (out.choices[0].message.content or "").strip().lower()
        return text.replace("\n", " ") if text.startswith("unsafe") else None
    except Exception as exc:
        log.warning("Moderation model unavailable: %s", exc)
        return None


def check_output(text: str) -> list[str]:
    flags = []
    if CANARY in text:
        flags.append("system_prompt_leak")
    return flags
