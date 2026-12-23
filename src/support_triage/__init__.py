"""Support Ticket Triage Copilot.

Deterministic, explainable triage for enterprise support queues:
category/severity classification, SLA breach-risk scoring, near-duplicate
detection, skill/capacity routing, next-best-action planning behind a
human-approval gate, and a full audit trail. Stdlib only.
"""
from .actions import plan_actions
from .classify import category_scores, classify, severity_from_score
from .digest import ShiftDigest, shift_digest
from .duplicates import find_duplicates, similarity, token_set
from .engine import TriageEngine
from .evaluation import evaluate
from .models import (ActionKind, Agent, AuditEntry, Category, Classification,
                     CustomerTier, DuplicateMatch, NextAction, RoutingDecision,
                     Severity, SlaAssessment, Ticket, TriageResult)
from .routing import QUEUE_BY_CATEGORY, route
from .sla import DEFAULT_POLICY, assess_sla
from .synthetic import SyntheticCase, default_agents, generate_cases, generate_tickets

__version__ = "0.1.0"
__all__ = [
    "ActionKind", "Agent", "AuditEntry", "Category", "Classification",
    "CustomerTier", "DEFAULT_POLICY", "DuplicateMatch", "NextAction",
    "QUEUE_BY_CATEGORY", "RoutingDecision", "Severity", "ShiftDigest",
    "SlaAssessment",
    "SyntheticCase", "Ticket", "TriageEngine", "TriageResult",
    "assess_sla", "category_scores", "classify", "default_agents",
    "evaluate", "find_duplicates", "generate_cases", "generate_tickets",
    "plan_actions", "route", "severity_from_score", "shift_digest",
    "similarity", "token_set",
]
