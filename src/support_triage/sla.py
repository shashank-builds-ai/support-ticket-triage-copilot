"""SLA policy and breach-risk scoring.

Risk is a logistic function of elapsed fraction of the SLA window plus
operational factors (queue load, reopens, tier, severity). It answers
"which tickets should a lead look at first?" — a ranking, not a promise.
"""
from __future__ import annotations

from .classify import sigmoid
from .models import CustomerTier, Severity, SlaAssessment, Ticket

# First-response / resolution target hours by severity (configurable).
DEFAULT_POLICY: dict[Severity, float] = {
    Severity.S1_CRITICAL: 4.0,
    Severity.S2_HIGH: 12.0,
    Severity.S3_MEDIUM: 48.0,
    Severity.S4_LOW: 120.0,
}

_TIER_FACTOR = {
    CustomerTier.ENTERPRISE: 0.5,
    CustomerTier.BUSINESS: 0.25,
    CustomerTier.STANDARD: 0.0,
    CustomerTier.FREE: -0.25,
}


def assess_sla(
    ticket: Ticket,
    severity: Severity,
    now: float,
    queue_load: float = 0.5,
    policy: dict[Severity, float] | None = None,
) -> SlaAssessment:
    """queue_load is 0..1 (fraction of team capacity already committed)."""
    if not 0.0 <= queue_load <= 1.0:
        raise ValueError("queue_load must be in [0, 1]")
    targets = policy or DEFAULT_POLICY
    target = targets[severity]
    elapsed = max(0.0, (now - ticket.created_at) / 3600.0)
    remaining = target - elapsed
    fraction = elapsed / target if target else 1.0

    factors: list[str] = [f"elapsed_fraction={fraction:.2f}"]
    # Logistic centred so ~70% of the window elapsed at average load is
    # roughly a coin flip; load/reopens/tier shift it.
    logit = -3.2 + 4.6 * fraction
    load_shift = 1.4 * (queue_load - 0.5)
    logit += load_shift
    factors.append(f"queue_load={queue_load:.2f}:{load_shift:+.2f}")
    if ticket.reopen_count:
        shift = min(1.2, 0.4 * ticket.reopen_count)
        logit += shift
        factors.append(f"reopens={ticket.reopen_count}:+{shift:.2f}")
    tier_shift = _TIER_FACTOR[ticket.tier]
    if tier_shift:
        logit += tier_shift
        factors.append(f"tier:{ticket.tier.value}:{tier_shift:+.2f}")
    if severity in (Severity.S1_CRITICAL, Severity.S2_HIGH):
        logit += 0.4
        factors.append("high_severity:+0.40")

    risk = sigmoid(logit)
    if remaining <= 0:
        band, risk = "breached", max(risk, 0.99)
    elif risk >= 0.7:
        band = "high"
    elif risk >= 0.4:
        band = "medium"
    else:
        band = "low"
    return SlaAssessment(
        severity=severity, target_hours=target, elapsed_hours=elapsed,
        remaining_hours=remaining, breach_risk=risk, risk_band=band,
        factors=tuple(factors),
    )
