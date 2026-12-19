"""Deterministic category + severity classification.

A weighted-lexicon classifier: every point of score is traceable to a term
or signal, which is what a support-operations team needs when a customer
asks "why was my ticket routed there?". No ML model, no network calls.
"""
from __future__ import annotations

import math
import re

from .models import Category, Classification, CustomerTier, Severity, Ticket

_TOKEN_RE = re.compile(r"[a-z0-9]+")

STOPWORDS = frozenset("""
a an the and or of to in on for with is are was were be been i we you my our
your it this that when how what why can cannot cant could would please help
me us them they he she at by from as but not no yes do does did have has had
here any also still just again since very really there then than too
""".split())


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def content_tokens(text: str) -> list[str]:
    return [t for t in tokenize(text) if t not in STOPWORDS and len(t) > 2]


# Weighted lexicon: phrase -> weight. Phrases match on the lowered text;
# single words match on token boundaries.
LEXICON: dict[Category, dict[str, float]] = {
    Category.BILLING: {
        "invoice": 3.0, "billing": 3.0, "charged twice": 4.0, "refund": 3.5,
        "payment failed": 3.5, "credit card": 2.5, "subscription renewal": 3.0,
        "price increase": 2.5, "overcharged": 4.0, "receipt": 2.0,
        "purchase order": 2.5, "tax exempt": 2.5, "seat count": 2.0,
        "plan upgrade": 2.0, "downgrade": 2.0, "charge": 1.5, "cost": 1.0,
    },
    Category.ACCOUNT_ACCESS: {
        "locked out": 4.0, "cannot log in": 4.0, "cant log in": 4.0,
        "password reset": 3.5, "sso": 3.0, "saml": 3.0, "two factor": 3.0,
        "2fa": 3.0, "mfa": 3.0, "access denied": 3.0, "permission": 2.0,
        "deactivated": 3.0, "invite link": 2.5, "login": 2.0, "sign in": 2.0,
        "account access": 3.5, "role assignment": 2.0,
    },
    Category.OUTAGE: {
        "outage": 4.5, "down for everyone": 5.0, "service unavailable": 4.5,
        "503": 3.5, "502": 3.5, "all users": 3.0, "entire team": 3.0,
        "nothing loads": 4.0, "site is down": 5.0, "platform down": 5.0,
        "status page": 2.0, "unreachable": 3.5, "timeouts everywhere": 4.0,
    },
    Category.BUG: {
        "error message": 2.5, "crashes": 3.5, "crash": 3.0, "bug": 3.0,
        "broken": 2.5, "regression": 3.5, "stack trace": 3.5,
        "500 error": 3.5, "does not save": 3.0, "data loss": 4.0,
        "incorrect results": 4.0, "dashboard": 1.0, "freezes": 3.0, "exception": 2.5,
        "worked yesterday": 2.5, "blank page": 2.5,
    },
    Category.FEATURE_REQUEST: {
        "feature request": 5.0, "would be great if": 3.5, "enhancement": 3.5,
        "please add": 3.0, "roadmap": 2.5, "wish": 2.0, "suggestion": 3.0,
        "dark mode": 2.0, "export to": 1.5, "support for": 1.5,
    },
    Category.SECURITY: {
        "security": 3.0, "breach": 4.5, "unauthorized access": 5.0,
        "suspicious login": 4.5, "phishing": 4.0, "vulnerability": 4.0,
        "penetration test": 3.5, "soc 2": 3.0, "gdpr": 3.0, "data export request": 2.5,
        "compromised": 4.5, "audit log": 2.0, "encryption": 2.0,
    },
    Category.INTEGRATION: {
        "api": 2.5, "webhook": 3.5, "integration": 3.5, "salesforce": 3.0,
        "slack integration": 3.5, "zapier": 3.0, "rate limit": 3.0,
        "429": 3.0, "sdk": 2.5, "oauth": 3.0, "sync failing": 3.5,
        "connector": 3.0, "rest endpoint": 3.0,
    },
    Category.HOW_TO: {
        "how do i": 4.0, "how to": 3.5, "documentation": 2.5,
        "tutorial": 3.0, "best practice": 3.0, "guide": 2.0,
        "configure": 1.5, "set up": 1.5, "training": 2.5, "onboarding": 2.0,
    },
}

# Severity signal terms: (phrase, points, label)
_SEVERITY_SIGNALS: tuple[tuple[str, float, str], ...] = (
    ("down for everyone", 45, "outage_impact"),
    ("site is down", 45, "outage_impact"),
    ("platform down", 45, "outage_impact"),
    ("outage", 35, "outage_impact"),
    ("data loss", 40, "data_loss"),
    ("security breach", 38, "security_incident"),
    ("unauthorized access", 30, "security_incident"),
    ("compromised", 28, "security_incident"),
    ("cannot log in", 20, "access_blocked"),
    ("locked out", 20, "access_blocked"),
    ("production", 10, "production_impact"),
    ("customers are affected", 20, "customer_impact"),
    ("revenue", 15, "revenue_impact"),
    ("urgent", 8, "urgency_language"),
    ("asap", 8, "urgency_language"),
    ("immediately", 10, "urgency_language"),
    ("critical", 10, "urgency_language"),
    ("blocked", 8, "work_blocked"),
    ("deadline today", 10, "deadline"),
    ("charged twice", 15, "financial_error"),
    ("overcharged", 12, "financial_error"),
    ("workaround", -8, "workaround_available"),
    ("minor", -10, "minor_language"),
    ("when you get a chance", -12, "low_urgency_language"),
    ("no rush", -12, "low_urgency_language"),
    ("feature request", -15, "feature_request"),
    ("how do i", -10, "how_to"),
)

_TIER_POINTS = {
    CustomerTier.ENTERPRISE: 8.0,
    CustomerTier.BUSINESS: 4.0,
    CustomerTier.STANDARD: 0.0,
    CustomerTier.FREE: -5.0,
}

_CATEGORY_BASE = {
    Category.OUTAGE: 30.0,
    Category.SECURITY: 20.0,
    Category.ACCOUNT_ACCESS: 18.0,
    Category.BUG: 18.0,
    Category.BILLING: 16.0,
    Category.INTEGRATION: 14.0,
    Category.OTHER: 8.0,
    Category.HOW_TO: 2.0,
    Category.FEATURE_REQUEST: -5.0,
}


def _phrase_present(lowered: str, tokens: set[str], phrase: str) -> bool:
    if " " in phrase or phrase.isdigit():
        return phrase in lowered
    return phrase in tokens


def category_scores(text: str) -> dict[Category, float]:
    lowered = text.lower()
    tokens = set(tokenize(text))
    scores: dict[Category, float] = {}
    for category, terms in LEXICON.items():
        total = 0.0
        for phrase, weight in terms.items():
            if _phrase_present(lowered, tokens, phrase):
                # Subject-line emphasis is handled by the caller duplicating
                # the subject; here a term counts once (no keyword stuffing).
                total += weight
        if total > 0:
            scores[category] = total
    return scores


def classify(ticket: Ticket) -> Classification:
    # Subject counts double: it is the customer's own summary.
    text = f"{ticket.subject}\n{ticket.subject}\n{ticket.body}"
    scores = category_scores(text)
    lowered = ticket.text.lower()
    tokens = set(tokenize(ticket.text))

    if scores:
        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0].value))
        category, top = ranked[0]
        second = ranked[1][1] if len(ranked) > 1 else 0.0
        # Confidence: share of evidence + margin over runner-up, squashed.
        share = top / sum(scores.values())
        margin = (top - second) / top if top else 0.0
        confidence = min(0.99, 0.25 + 0.35 * share + 0.25 * margin
                         + 0.15 * min(1.0, top / 12.0))
    else:
        category, confidence = Category.OTHER, 0.30
        ranked = []

    signals: list[str] = []
    score = _CATEGORY_BASE[category]
    signals.append(f"category_base:{category.value}={score:g}")
    best_by_label: dict[str, float] = {}
    for phrase, points, label in _SEVERITY_SIGNALS:
        if _phrase_present(lowered, tokens, phrase):
            if label not in best_by_label or abs(points) > abs(best_by_label[label]):
                best_by_label[label] = points
    for label, points in best_by_label.items():
        score += points
        signals.append(f"{label}:{points:+g}")
    tier_points = _TIER_POINTS[ticket.tier]
    if tier_points:
        score += tier_points
        signals.append(f"tier:{ticket.tier.value}={tier_points:+g}")
    if ticket.users_affected >= 100:
        score += 18
        signals.append("users_affected>=100:+18")
    elif ticket.users_affected >= 20:
        score += 10
        signals.append("users_affected>=20:+10")
    elif ticket.users_affected >= 5:
        score += 5
        signals.append("users_affected>=5:+5")
    if ticket.reopen_count:
        pts = min(15.0, 5.0 * ticket.reopen_count)
        score += pts
        signals.append(f"reopens={ticket.reopen_count}:+{pts:g}")

    severity = severity_from_score(score)
    return Classification(
        category=category,
        category_confidence=confidence,
        severity=severity,
        severity_score=score,
        signals=tuple(signals),
        category_scores=tuple((c.value, s) for c, s in ranked),
    )


def severity_from_score(score: float) -> Severity:
    if score >= 85:
        return Severity.S1_CRITICAL
    if score >= 40:
        return Severity.S2_HIGH
    if score >= 18:
        return Severity.S3_MEDIUM
    return Severity.S4_LOW


def sigmoid(x: float) -> float:
    if x < -60:
        return 0.0
    if x > 60:
        return 1.0
    return 1.0 / (1.0 + math.exp(-x))
