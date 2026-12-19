"""Next-best-action planning with a human-approval gate.

Rule of the house: internal actions (assign, escalate, link) may run
automatically. Anything a customer will see, or that moves money or
credentials, needs a human unless it is low-severity, high-confidence,
and routine. The gate always explains itself.
"""
from __future__ import annotations

from .models import (ActionKind, Category, Classification, DuplicateMatch,
                     NextAction, RoutingDecision, Severity, SlaAssessment,
                     Ticket)

CONFIDENCE_FLOOR = 0.55


def _gate(kind: ActionKind, classification: Classification,
          ticket: Ticket) -> tuple[bool, str]:
    """Return (requires_approval, reason) for a customer-facing action."""
    if kind in (ActionKind.ISSUE_REFUND, ActionKind.RESET_CREDENTIALS):
        return True, "financial/credential action always needs a human"
    if classification.category is Category.SECURITY:
        return True, "security-category ticket: human reviews all customer contact"
    if classification.severity in (Severity.S1_CRITICAL, Severity.S2_HIGH):
        return True, f"{classification.severity.value} severity: human approves customer-facing text"
    if classification.category_confidence < CONFIDENCE_FLOOR:
        return True, (f"classification confidence "
                      f"{classification.category_confidence:.2f} below {CONFIDENCE_FLOOR}")
    if ticket.reopen_count >= 2:
        return True, "ticket reopened twice or more: human owns the reply"
    return False, ""


def plan_actions(ticket: Ticket, classification: Classification,
                 sla: SlaAssessment, routing: RoutingDecision,
                 duplicates: list[DuplicateMatch]) -> list[NextAction]:
    actions: list[NextAction] = []

    def add(kind: ActionKind, rationale: str) -> None:
        if kind in {a.kind for a in actions}:
            return
        needs, reason = (False, "")
        from .models import CUSTOMER_FACING
        if kind in CUSTOMER_FACING:
            needs, reason = _gate(kind, classification, ticket)
        actions.append(NextAction(kind, rationale, needs, reason))

    if duplicates and duplicates[0].similarity >= 0.88:
        add(ActionKind.LINK_DUPLICATE,
            f"near-duplicate of {duplicates[0].ticket_id} "
            f"(similarity {duplicates[0].similarity:.2f})")
        add(ActionKind.CLOSE_AS_DUPLICATE,
            "close in favour of the original so the customer gets one thread")
    elif duplicates:
        add(ActionKind.LINK_DUPLICATE,
            f"possible duplicate of {duplicates[0].ticket_id} "
            f"(similarity {duplicates[0].similarity:.2f}); link for context")

    if classification.category is Category.OUTAGE or \
            classification.severity is Severity.S1_CRITICAL:
        add(ActionKind.CREATE_INCIDENT, "critical/outage: open an incident record")
        add(ActionKind.ESCALATE_ONCALL, "page the on-call engineer")
        add(ActionKind.SEND_STATUS_UPDATE,
            "acknowledge impact and set update cadence for the customer")

    if sla.risk_band in ("high", "breached"):
        add(ActionKind.ESCALATE_ONCALL,
            f"SLA breach risk {sla.breach_risk:.2f} ({sla.risk_band})")

    if routing.owner_id:
        add(ActionKind.ASSIGN_OWNER, f"route to {routing.owner_id} in {routing.queue}")
    else:
        add(ActionKind.ESCALATE_ONCALL,
            "no owner available; lead must assign from overflow")

    text = ticket.text.lower()
    if "charged twice" in text or "overcharged" in text or "refund" in text:
        add(ActionKind.ISSUE_REFUND, "customer reports a billing error / asks for a refund")
    if classification.category is Category.ACCOUNT_ACCESS and \
            ("locked out" in text or "password" in text):
        add(ActionKind.RESET_CREDENTIALS, "restore account access after identity check")

    if classification.category_confidence < CONFIDENCE_FLOOR:
        add(ActionKind.REQUEST_INFO,
            "low classification confidence; ask a clarifying question")
    elif not any(a.customer_facing for a in actions):
        add(ActionKind.AUTO_REPLY,
            "routine ticket: send acknowledgement with queue and ETA")
    return actions
