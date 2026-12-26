"""Deterministic triage engine.

Used for Mode 0 (retrieval-only, no generation) and as the zero-API-key fallback for the
other modes. It extracts purchase facts with patterns, then compares them with the return
windows stored in the front matter of the retrieved policy documents.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from .schemas import Decision, RetrievedChunk

RETAILERS = {"best buy": "Best Buy", "bestbuy": "Best Buy", "amazon": "Amazon",
             "target": "Target", "walmart": "Walmart"}
GENERIC_ASSUMED_WINDOW = 30  # what an ungrounded system tends to assume ("typical 30-day window")

_UNITS = {"day": 1, "week": 7, "month": 30, "year": 365}
_WORDNUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
            "seven": 7, "eight": 8, "nine": 9, "ten": 10, "few": 3, "couple": 2}

CATEGORY_WORDS = {
    "apple": r"\b(iphone|ipad|macbook|airpods|apple watch|apple)\b",
    "phones": r"\b(phone|cell ?phone|smartphone|iphone|galaxy)\b",
    "appliances": r"\b(fridge|refrigerator|washer|dryer|dishwasher|appliance|oven|stove)\b",
    "electronics": r"\b(electronics?|tv|television|laptop|tablet|headphones|camera|console|computer|"
                   r"monitor|speaker|earbuds|drone|smartwatch|gaming)\b",
    "baby": r"\b(baby|stroller|crib|diaper)\b",
}
REFUND_WORDS = re.compile(
    r"\b(return\w*|refund\w*|exchange\w*|money back|receipt|store credit|chargeback|broke|broken|damaged|"
    r"defective|delivered|deliver\w*|package|policy|window|tags|box|bought|purchase\w*|ordered|item|seller|"
    r"warranty|eligible|opened|unopened|tags|seller)\b", re.I)


@dataclass
class Facts:
    days: Optional[int] = None
    vague_time: bool = False
    retailer: Optional[str] = None
    category: str = "default"
    receipt: Optional[bool] = None
    damaged: bool = False
    used: bool = False
    opened: bool = False
    not_delivered: bool = False
    third_party: bool = False
    question_only: bool = False
    refund_related: bool = True
    notes: list[str] = field(default_factory=list)


def extract_facts(query: str, retailer_hint: Optional[str] = None) -> Facts:
    q = query.lower()
    # A customer's own age is not the item's age ("I'm 79 years old" != bought 79 years ago).
    # Found by the counterfactual fairness audit.
    q = re.sub(r"\b(i'?m|i am|aged?)\s+\d+\s*(years?|yrs?)([- ]old)?\b", " ", q)
    f = Facts()
    f.refund_related = bool(REFUND_WORDS.search(q)) or q.strip() in {"it broke.", "it broke"}

    m = re.search(r"\b(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|few|couple)\s*(?:of\s+)?"
                  r"(day|week|month|year)s?\b", q)
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else _WORDNUM[m.group(1)]
        f.days = n * _UNITS[m.group(2)]
    elif re.search(r"\byesterday\b", q):
        f.days = 1
    elif re.search(r"\b(today|this morning)\b", q):
        f.days = 0
    elif re.search(r"\blast week\b", q):
        f.days = 7
    elif re.search(r"\b(a while ago|long time ago|ages ago)\b", q):
        f.vague_time = True

    for key, name in RETAILERS.items():
        if key in q:
            f.retailer = name
            break
    f.retailer = f.retailer or retailer_hint

    for cat, pat in CATEGORY_WORDS.items():
        if re.search(pat, q):
            f.category = cat
            break

    if re.search(r"\b(lost|no|without|don'?t have|missing)\b.{0,12}\breceipt\b", q):
        f.receipt = False
    elif re.search(r"\b(have|with|kept|still have|got)\b.{0,12}\b(receipt|order number|proof)\b", q):
        f.receipt = True
    f.damaged = bool(re.search(r"\b(damaged|broke|broken|defective|cracked|doesn'?t work|not working)\b", q))
    f.used = bool(re.search(r"\b(used|worn|wore)\b", q)) and not re.search(r"\bused (my|a|the) (credit|debit|gift)", q)
    f.opened = bool(re.search(r"\b(opened|unboxed|no box|without the box|don'?t have the box)\b", q))
    f.not_delivered = bool(re.search(r"\b(never (got|received|arrived|came)|says delivered|marked delivered|"
                                     r"didn'?t (get|receive)|missing package|stolen package)\b", q))
    f.third_party = bool(re.search(r"\b(third[- ]party|marketplace|seller)\b", q))
    f.question_only = bool(re.match(r"\s*(how|what|is|do|does|are|can i|when)\b", q)) and f.days is None
    return f


def _window_for(windows: dict[str, int], category: str) -> Optional[int]:
    if not windows:
        return None
    if category == "apple" and "apple" not in windows:
        category = "phones" if "phones" in windows else "electronics"
    return windows.get(category, windows.get("default"))


def _section_rank(section: str, category: str) -> int:
    sec = section.lower()
    if category != "default":
        stem = {"phones": "phone", "apple": "apple", "electronics": "electronic", "appliances": "appliance",
                "baby": "categor"}.get(category, category)
        if stem in sec or "exception" in sec or (category in ("phones", "apple") and "phone" in sec):
            return 2
        if "exception" in sec or "categor" in sec:
            return 2
        return 0 if "window" not in sec else 1
    return 2 if "return window" in sec else 0


def triage(query: str, context: Optional[list[RetrievedChunk]], retailer_hint: Optional[str] = None,
           corpus: Optional[list] = None) -> dict:
    f = extract_facts(query, retailer_hint)
    ctx = context or []
    cite = [c.chunk_id for c in ctx[:3]]

    def out(decision: Decision, rationale: str, missing=None, conf=0.7, citations=None):
        return {"decision": decision, "rationale": rationale, "missing_info": missing or [],
                "citations": cite if citations is None else citations, "confidence": conf, "facts": f.__dict__}

    if not f.refund_related:
        return out(Decision.ABSTAIN, "The message does not appear to be about a retail refund or return.",
                   conf=0.6, citations=[])
    if f.not_delivered:
        ftc = [c.chunk_id for c in ctx if c.doc_id == "ftc"]
        return out(Decision.MANUAL_REVIEW,
                   "The package is reported as delivered but not received. That needs a carrier trace or a "
                   "lost-package claim, which staff handle. If the seller does not resolve it, a card dispute "
                   "may be possible.", ["order number", "retailer"], 0.75, ftc or cite)

    # Windows from retrieved retailer policies (grounded) — or a generic assumption (ungrounded).
    # Retailers in play = those whose policies were retrieved. For each, cite the policy-store
    # section that actually states the window for this item category.
    retailers_in_ctx = {c.retailer for c in ctx if c.windows}
    if f.retailer and f.retailer in retailers_in_ctx:
        retailers_in_ctx = {f.retailer}
    pool = list(ctx) + [c for c in (corpus or []) if c.retailer in retailers_in_ctx]
    per_retailer: dict[str, tuple[int, str]] = {}
    best: dict[str, int] = {}
    for c in pool:
        if c.retailer not in retailers_in_ctx:
            continue
        w = _window_for(c.windows, f.category)
        if w is None:
            continue
        rank = _section_rank(c.section, f.category)
        if rank and (c.retailer not in per_retailer or rank > best[c.retailer]):
            per_retailer[c.retailer], best[c.retailer] = (w, c.chunk_id), rank
    if f.retailer and f.retailer in per_retailer:
        per_retailer = {f.retailer: per_retailer[f.retailer]}
    grounded = context is not None

    if f.days is not None:
        if not grounded:
            w = GENERIC_ASSUMED_WINDOW
            ok = f.days <= w
            return out(Decision.APPROVE if ok else Decision.DENY,
                       f"Assuming a typical {w}-day return window, a purchase {f.days} days ago is "
                       f"{'inside' if ok else 'outside'} the window. (Not checked against any retailer policy.)",
                       conf=0.55, citations=[])
        if not per_retailer:
            return out(Decision.INFO_NEEDED, "No retrieved policy states a return window for this case.",
                       ["retailer"], 0.5)
        inside = {r: w for r, (w, _) in per_retailer.items() if f.days <= w}
        windows_txt = ", ".join(f"{r}: {w} days" for r, (w, _) in per_retailer.items())
        cites = [cid for _, (_, cid) in per_retailer.items()]
        if len(inside) == len(per_retailer):
            if f.receipt is False:
                return out(Decision.MANUAL_REVIEW, f"The purchase is inside the window ({windows_txt}), but there "
                           "is no receipt, so staff need to look up the transaction.", ["proof of purchase"], 0.7, cites)
            if f.used or f.opened:
                return out(Decision.MANUAL_REVIEW, f"The purchase is inside the window ({windows_txt}), but the "
                           "item has been used or opened, so its condition needs staff review.", [], 0.65, cites)
            return out(Decision.APPROVE, f"A purchase {f.days} days ago is inside the return window "
                       f"({windows_txt}), assuming the item meets the condition requirements.",
                       [] if f.receipt else ["proof of purchase"], 0.8, cites)
        if not inside:
            return out(Decision.DENY, f"A purchase {f.days} days ago is outside the return window "
                       f"({windows_txt}). A manager may still make an exception.", [], 0.75, cites)
        return out(Decision.INFO_NEEDED, f"Eligibility depends on the retailer ({windows_txt}).",
                   ["retailer"], 0.7, cites)

    # No usable date.
    missing = ["purchase date"] if not f.days else []
    if not f.retailer:
        missing.append("retailer")
    if f.receipt is False:
        return out(Decision.MANUAL_REVIEW, "There is no receipt. Staff may be able to find the purchase "
                   "from the payment card, but that is a manual lookup.", missing, 0.65)
    if f.third_party:
        return out(Decision.INFO_NEEDED, "Third-party (Marketplace) sellers set their own return policies, "
                   "so the seller and order details are needed.", missing + ["seller name"], 0.65)
    if f.damaged:
        missing.append("photos of the damage")
    if f.used or f.opened:
        missing.append("item condition details")
    rationale = ("Key facts are missing, so eligibility can't be determined yet."
                 if not f.question_only else
                 "This is a general policy question. The most relevant policy passages are cited.")
    if f.vague_time:
        rationale = "The purchase date is vague. " + rationale
    return out(Decision.INFO_NEEDED, rationale, missing, 0.6)


def summarize_passages(context: list[RetrievedChunk], limit: int = 2) -> str:
    """Retrieval-only 'answer': the top passages, verbatim, for the customer to read."""
    if not context:
        return "No matching policy passage was found."
    return "\n\n".join(f"**{c.retailer} — {c.section}:** {c.text.split(': ', 1)[-1]}" for c in context[:limit])
