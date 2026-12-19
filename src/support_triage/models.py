"""Domain models for enterprise support-ticket triage.

All timestamps are epoch seconds (float) so the engine is timezone-free and
deterministic in tests; callers convert at their own boundary.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum


class Category(str, Enum):
    BILLING = "billing"
    ACCOUNT_ACCESS = "account_access"
    OUTAGE = "outage"
    BUG = "bug"
    FEATURE_REQUEST = "feature_request"
    SECURITY = "security"
    INTEGRATION = "integration"
    HOW_TO = "how_to"
    OTHER = "other"


class Severity(str, Enum):
    S1_CRITICAL = "S1"
    S2_HIGH = "S2"
    S3_MEDIUM = "S3"
    S4_LOW = "S4"

    @property
    def rank(self) -> int:
        """Lower is more urgent."""
        return int(self.value[1])


class CustomerTier(str, Enum):
    ENTERPRISE = "enterprise"
    BUSINESS = "business"
    STANDARD = "standard"
    FREE = "free"


class ActionKind(str, Enum):
    AUTO_REPLY = "auto_reply"                # customer-facing
    SEND_STATUS_UPDATE = "send_status_update"  # customer-facing
    ISSUE_REFUND = "issue_refund"            # customer-facing + financial
    RESET_CREDENTIALS = "reset_credentials"  # customer-facing + security
    ESCALATE_ONCALL = "escalate_oncall"      # internal
    ASSIGN_OWNER = "assign_owner"            # internal
    LINK_DUPLICATE = "link_duplicate"        # internal
    REQUEST_INFO = "request_info"            # customer-facing
    CREATE_INCIDENT = "create_incident"      # internal
    CLOSE_AS_DUPLICATE = "close_as_duplicate"  # customer-facing


CUSTOMER_FACING = frozenset({
    ActionKind.AUTO_REPLY, ActionKind.SEND_STATUS_UPDATE,
    ActionKind.ISSUE_REFUND, ActionKind.RESET_CREDENTIALS,
    ActionKind.REQUEST_INFO, ActionKind.CLOSE_AS_DUPLICATE,
})


@dataclass(frozen=True)
class Ticket:
    ticket_id: str
    subject: str
    body: str
    customer_id: str
    created_at: float
    tier: CustomerTier = CustomerTier.STANDARD
    channel: str = "email"
    users_affected: int = 1
    reopen_count: int = 0
    product_area: str = ""
    # Ground truth, only populated by the synthetic generator / evaluation.
    true_category: Category | None = None
    true_severity: Severity | None = None
    duplicate_of: str | None = None
    will_breach_sla: bool | None = None

    def __post_init__(self) -> None:
        if not self.ticket_id.strip():
            raise ValueError("ticket_id must be non-empty")
        if not (self.subject.strip() or self.body.strip()):
            raise ValueError("ticket needs a subject or a body")
        if self.users_affected < 0:
            raise ValueError("users_affected must be >= 0")
        if self.reopen_count < 0:
            raise ValueError("reopen_count must be >= 0")

    @property
    def text(self) -> str:
        return f"{self.subject}\n{self.body}"


@dataclass(frozen=True)
class Agent:
    agent_id: str
    skills: frozenset[Category]
    capacity: int = 10          # max concurrent open tickets
    open_tickets: int = 0
    on_shift: bool = True
    senior: bool = False

    def __post_init__(self) -> None:
        if self.capacity <= 0:
            raise ValueError("capacity must be positive")
        if self.open_tickets < 0:
            raise ValueError("open_tickets must be >= 0")

    @property
    def load_ratio(self) -> float:
        return self.open_tickets / self.capacity

    @property
    def available(self) -> bool:
        return self.on_shift and self.open_tickets < self.capacity


@dataclass(frozen=True)
class Classification:
    category: Category
    category_confidence: float
    severity: Severity
    severity_score: float
    signals: tuple[str, ...] = ()
    category_scores: tuple[tuple[str, float], ...] = ()

    def to_dict(self) -> dict:
        return {
            "category": self.category.value,
            "category_confidence": round(self.category_confidence, 4),
            "severity": self.severity.value,
            "severity_score": round(self.severity_score, 4),
            "signals": list(self.signals),
            "category_scores": {k: round(v, 3) for k, v in self.category_scores},
        }


@dataclass(frozen=True)
class DuplicateMatch:
    ticket_id: str
    similarity: float
    shared_tokens: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {"ticket_id": self.ticket_id,
                "similarity": round(self.similarity, 4),
                "shared_tokens": list(self.shared_tokens)}


@dataclass(frozen=True)
class SlaAssessment:
    severity: Severity
    target_hours: float
    elapsed_hours: float
    remaining_hours: float
    breach_risk: float          # 0..1
    risk_band: str              # low | medium | high | breached
    factors: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "severity": self.severity.value,
            "target_hours": self.target_hours,
            "elapsed_hours": round(self.elapsed_hours, 3),
            "remaining_hours": round(self.remaining_hours, 3),
            "breach_risk": round(self.breach_risk, 4),
            "risk_band": self.risk_band,
            "factors": list(self.factors),
        }


@dataclass(frozen=True)
class RoutingDecision:
    queue: str
    owner_id: str | None
    reason: str
    candidates_considered: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class NextAction:
    kind: ActionKind
    rationale: str
    requires_human_approval: bool
    approval_reason: str = ""

    @property
    def customer_facing(self) -> bool:
        return self.kind in CUSTOMER_FACING

    def to_dict(self) -> dict:
        return {
            "kind": self.kind.value,
            "rationale": self.rationale,
            "customer_facing": self.customer_facing,
            "requires_human_approval": self.requires_human_approval,
            "approval_reason": self.approval_reason,
        }


@dataclass(frozen=True)
class AuditEntry:
    sequence: int
    ticket_id: str
    event: str
    detail: str
    at: float

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class TriageResult:
    ticket_id: str
    classification: Classification
    sla: SlaAssessment
    routing: RoutingDecision
    duplicates: list[DuplicateMatch] = field(default_factory=list)
    actions: list[NextAction] = field(default_factory=list)
    audit: list[AuditEntry] = field(default_factory=list)

    @property
    def needs_approval(self) -> bool:
        return any(a.requires_human_approval for a in self.actions)

    def to_dict(self) -> dict:
        return {
            "ticket_id": self.ticket_id,
            "classification": self.classification.to_dict(),
            "sla": self.sla.to_dict(),
            "routing": self.routing.to_dict(),
            "duplicates": [d.to_dict() for d in self.duplicates],
            "actions": [a.to_dict() for a in self.actions],
            "needs_human_approval": self.needs_approval,
            "audit": [e.to_dict() for e in self.audit],
        }
