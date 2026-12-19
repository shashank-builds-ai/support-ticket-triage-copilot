"""CLI: demo | evaluate | triage. All output is JSON."""
from __future__ import annotations

import argparse
import json
import sys
import time

from .engine import TriageEngine
from .evaluation import evaluate
from .models import CustomerTier, Ticket
from .synthetic import BASE_TS, default_agents, generate_cases


def ticket_from_dict(data: dict) -> Ticket:
    return Ticket(
        ticket_id=str(data["ticket_id"]),
        subject=str(data.get("subject", "")),
        body=str(data.get("body", "")),
        customer_id=str(data.get("customer_id", "cust-unknown")),
        created_at=float(data.get("created_at", BASE_TS)),
        tier=CustomerTier(str(data.get("tier", "standard")).lower()),
        channel=str(data.get("channel", "email")),
        users_affected=int(data.get("users_affected", 1)),
        reopen_count=int(data.get("reopen_count", 0)),
        product_area=str(data.get("product_area", "")),
    )


def _demo(seed: int) -> dict:
    cases = generate_cases(seed=seed, n=60)
    engine = TriageEngine(agents=default_agents())
    now = max(c.now for c in cases)
    queue = engine.triage_batch([c.ticket for c in cases], now=now, queue_load=0.7)
    return {
        "demo": "synthetic tickets, prioritised work queue (top 5 shown)",
        "tickets_triaged": len(queue),
        "needs_human_approval": sum(1 for r in queue if r.needs_approval),
        "top_of_queue": [r.to_dict() for r in queue[:5]],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="support-triage",
                                     description="Enterprise support ticket triage copilot")
    sub = parser.add_subparsers(dest="command", required=True)

    p_demo = sub.add_parser("demo", help="triage a synthetic batch, print JSON")
    p_demo.add_argument("--seed", type=int, default=42)

    p_eval = sub.add_parser("evaluate", help="metrics on synthetic ground truth")
    p_eval.add_argument("--seed", type=int, default=42)
    p_eval.add_argument("--n", type=int, default=400)

    p_tri = sub.add_parser("triage", help="triage ticket(s) from a JSON file or flags")
    p_tri.add_argument("--input", help="JSON file: one ticket object or a list")
    p_tri.add_argument("--subject", default="")
    p_tri.add_argument("--body", default="")
    p_tri.add_argument("--tier", default="standard")
    p_tri.add_argument("--users-affected", type=int, default=1)
    p_tri.add_argument("--queue-load", type=float, default=0.5)

    args = parser.parse_args(argv)
    if args.command == "demo":
        print(json.dumps(_demo(args.seed), indent=2))
    elif args.command == "evaluate":
        print(json.dumps(evaluate(seed=args.seed, n=args.n), indent=2))
    else:
        engine = TriageEngine()
        if args.input:
            with open(args.input, encoding="utf-8") as fh:
                payload = json.load(fh)
            items = payload if isinstance(payload, list) else [payload]
            tickets = [ticket_from_dict(d) for d in items]
            now = max(t.created_at for t in tickets)
            results = engine.triage_batch(tickets, now=now,
                                          queue_load=args.queue_load)
            print(json.dumps([r.to_dict() for r in results], indent=2))
        elif args.subject or args.body:
            ticket = Ticket("T-CLI-1", args.subject, args.body, "cust-cli",
                            time.time(), tier=CustomerTier(args.tier.lower()),
                            users_affected=args.users_affected)
            result = engine.triage(ticket, queue_load=args.queue_load)
            print(json.dumps(result.to_dict(), indent=2))
        else:
            parser.error("triage needs --input or --subject/--body")
    return 0


if __name__ == "__main__":
    sys.exit(main())
