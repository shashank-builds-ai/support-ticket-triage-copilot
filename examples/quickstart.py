"""Programmatic quickstart: triage a small batch and print the work queue."""
import json

from support_triage import CustomerTier, Ticket, TriageEngine

BASE = 1_767_225_600.0
tickets = [
    Ticket("T-1", "Platform down - 503 everywhere",
           "Platform down since 09:00. All users see 503. Urgent, production.",
           "cust-acme", BASE, tier=CustomerTier.ENTERPRISE, users_affected=800),
    Ticket("T-2", "How do I export a report?",
           "How do I export the analytics report? A guide would help, no rush.",
           "cust-globex", BASE, tier=CustomerTier.STANDARD),
]

engine = TriageEngine()
queue = engine.triage_batch(tickets, now=BASE + 3600, queue_load=0.7)
print(json.dumps([r.to_dict() for r in queue], indent=2))
