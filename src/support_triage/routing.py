"""Queue + owner routing by skill, seniority need, and capacity."""
from __future__ import annotations

from .models import Agent, Category, Classification, RoutingDecision

QUEUE_BY_CATEGORY: dict[Category, str] = {
    Category.BILLING: "billing-ops",
    Category.ACCOUNT_ACCESS: "identity-support",
    Category.OUTAGE: "incident-response",
    Category.BUG: "product-support",
    Category.FEATURE_REQUEST: "product-feedback",
    Category.SECURITY: "trust-and-safety",
    Category.INTEGRATION: "developer-support",
    Category.HOW_TO: "general-support",
    Category.OTHER: "general-support",
}

OVERFLOW_QUEUE = "triage-overflow"


def route(classification: Classification, agents: list[Agent]) -> RoutingDecision:
    queue = QUEUE_BY_CATEGORY[classification.category]
    needs_senior = classification.severity.rank <= 2
    skilled = [a for a in agents if classification.category in a.skills]
    available = [a for a in skilled if a.available]

    if not available:
        reason = ("no skilled agent on shift with capacity"
                  if skilled else "no agent has this skill")
        return RoutingDecision(OVERFLOW_QUEUE, None,
                               f"{reason}; parked in overflow for lead assignment",
                               candidates_considered=len(skilled))

    def score(agent: Agent) -> tuple:
        # Prefer senior for S1/S2, then least loaded, then stable id order.
        senior_bonus = 0 if (agent.senior or not needs_senior) else 1
        return (senior_bonus, round(agent.load_ratio, 4), agent.agent_id)

    chosen = min(available, key=score)
    reason = (
        f"skill match for {classification.category.value}; "
        f"load {chosen.open_tickets}/{chosen.capacity}"
        + ("; senior for high severity" if needs_senior and chosen.senior else "")
    )
    return RoutingDecision(queue, chosen.agent_id, reason,
                           candidates_considered=len(available))
