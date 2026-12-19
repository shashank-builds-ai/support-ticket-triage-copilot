"""TriageEngine: classify -> duplicates -> SLA -> routing -> actions -> audit."""
from __future__ import annotations

import dataclasses
import threading

from .actions import plan_actions
from .classify import classify
from .duplicates import DEFAULT_THRESHOLD, find_duplicates
from .models import Agent, AuditEntry, Severity, Ticket, TriageResult
from .routing import route
from .sla import assess_sla
from .synthetic import default_agents


class TriageEngine:
    def __init__(self, agents: list[Agent] | None = None,
                 duplicate_threshold: float = DEFAULT_THRESHOLD,
                 sla_policy: dict[Severity, float] | None = None) -> None:
        self.agents = agents if agents is not None else default_agents()
        self.duplicate_threshold = duplicate_threshold
        self.sla_policy = sla_policy
        self._audit: list[AuditEntry] = []
        self._seen: dict[str, TriageResult] = {}
        self._lock = threading.Lock()

    @property
    def audit_log(self) -> list[AuditEntry]:
        return list(self._audit)

    def _log(self, ticket_id: str, event: str, detail: str, at: float) -> AuditEntry:
        entry = AuditEntry(len(self._audit) + 1, ticket_id, event, detail, at)
        self._audit.append(entry)
        return entry

    def triage(self, ticket: Ticket, now: float | None = None,
               existing: list[Ticket] | None = None,
               queue_load: float = 0.5) -> TriageResult:
        """Triage one ticket. Re-submitting the same ticket_id is idempotent:
        the original result is returned and the resubmission is audited."""
        now = ticket.created_at if now is None else now
        with self._lock:
            if ticket.ticket_id in self._seen:
                self._log(ticket.ticket_id, "duplicate_submission_ignored",
                          "ticket_id already triaged; returning original result", now)
                cached = self._seen[ticket.ticket_id]
                return dataclasses.replace(
                    cached, duplicates=list(cached.duplicates),
                    actions=list(cached.actions), audit=list(cached.audit))

            entries: list[AuditEntry] = []
            classification = classify(ticket)
            entries.append(self._log(
                ticket.ticket_id, "classified",
                f"{classification.category.value}/{classification.severity.value} "
                f"confidence={classification.category_confidence:.2f}", now))

            duplicates = find_duplicates(ticket, existing or [],
                                         threshold=self.duplicate_threshold)
            if duplicates:
                entries.append(self._log(
                    ticket.ticket_id, "duplicates_found",
                    ", ".join(f"{d.ticket_id}@{d.similarity:.2f}" for d in duplicates),
                    now))

            sla = assess_sla(ticket, classification.severity, now, queue_load,
                             policy=self.sla_policy)
            entries.append(self._log(
                ticket.ticket_id, "sla_assessed",
                f"breach_risk={sla.breach_risk:.2f} band={sla.risk_band}", now))

            routing = route(classification, self.agents)
            entries.append(self._log(
                ticket.ticket_id, "routed",
                f"queue={routing.queue} owner={routing.owner_id} ({routing.reason})",
                now))

            actions = plan_actions(ticket, classification, sla, routing, duplicates)
            for action in actions:
                entries.append(self._log(
                    ticket.ticket_id, "action_planned",
                    f"{action.kind.value}"
                    + (f" [approval: {action.approval_reason}]"
                       if action.requires_human_approval else " [auto]"),
                    now))

            result = TriageResult(ticket.ticket_id, classification, sla, routing,
                                  duplicates, actions, entries)
            self._seen[ticket.ticket_id] = result
            return result

    def triage_batch(self, tickets: list[Ticket], now: float,
                     queue_load: float = 0.5) -> list[TriageResult]:
        """Triage in arrival order (later tickets can duplicate earlier ones),
        return a work queue sorted by severity then SLA breach risk."""
        results: list[TriageResult] = []
        seen_tickets: list[Ticket] = []
        for ticket in tickets:
            results.append(self.triage(ticket, now=now, existing=seen_tickets,
                                       queue_load=queue_load))
            seen_tickets.append(ticket)
        return sorted(results,
                      key=lambda r: (r.classification.severity.rank,
                                     -r.sla.breach_risk, r.ticket_id))
