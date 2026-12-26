"""Command line: `refundbot ask "..."`, `refundbot compare "..."`, `refundbot eval`, `refundbot providers`."""
from __future__ import annotations

import argparse

from .llm import provider_status
from .pipeline import compare_modes, triage
from .schemas import Mode, TriageRequest


def main(argv=None):
    ap = argparse.ArgumentParser(prog="refundbot")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("ask", help="triage one message")
    a.add_argument("query")
    a.add_argument("--mode", default="rag", choices=[m.value for m in Mode])
    a.add_argument("--model", default=None)
    a.add_argument("--retailer", default=None)
    a.add_argument("--json", action="store_true")
    c = sub.add_parser("compare", help="run all three modes")
    c.add_argument("query")
    c.add_argument("--model", default=None)
    sub.add_parser("providers", help="list model providers and whether a key is set")
    e = sub.add_parser("eval", help="run the evaluation harness (same flags as python -m refundbot.evaluation)")
    e.add_argument("rest", nargs=argparse.REMAINDER)
    args = ap.parse_args(argv)

    if args.cmd == "ask":
        r = triage(TriageRequest(query=args.query, mode=Mode(args.mode), model=args.model, retailer=args.retailer))
        if args.json:
            print(r.model_dump_json(indent=2, exclude={"retrieved"}))
        else:
            print(f"[{r.decision.value}] ({r.model}, {r.latency_ms} ms)\n{r.rationale}\n\n{r.customer_message}")
            if r.citations:
                print("\nCitations:", ", ".join(r.citations))
    elif args.cmd == "compare":
        for mode, r in compare_modes(args.query, args.model).items():
            print(f"{mode:15s} {r.decision.value:14s} {r.rationale[:100]}")
    elif args.cmd == "providers":
        for p in provider_status():
            print(f"{'✓' if p['ready'] else '·'} {p['name']:32s} {p['model']}")
    elif args.cmd == "eval":
        from .evaluation import main as eval_main
        eval_main(args.rest)


if __name__ == "__main__":
    main()
