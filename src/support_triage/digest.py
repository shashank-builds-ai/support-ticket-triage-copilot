"""Shift-handover digest: the queue, summarised for the next human.

Triage produces a prioritised per-ticket queue; a shift handover needs
the opposite view -- totals first, then the short watchlist that must
not slip.  This module aggregates ``TriageResult``s into counts by
category / severity / queue / owner, the SLA watchlist (breached and
high-risk first, then by remaining time), tickets still waiting on a
human approval, unassigned tickets, and duplicate clusters -- as a
JSON-able dict for systems and a Markdown digest a lead can paste into
the handover channel.  It is a pure aggregation of results the engine
already produced: no re-classification, so the digest can never
disagree with the queue it summarises.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Sequence

from .models import Severity, TriageResult

_BAND_ORDER = {"breached": 0, "high": 1, "medium": 2, "low": 3}


@dataclass(frozen=True)
class ShiftDigest:
    total_tickets: int
    by_category: dict[str, int]
    by_severity: dict[str, int]
    by_queue: dict[str, int]
    by_owner: dict[str, int]          # owner_id -> assigned tickets
    unassigned: tuple[str, ...]       # ticket_ids with no owner
    needs_approval: tuple[str, ...]   # ticket_ids gated on a human
    sla_watchlist: tuple[dict, ...]   # breached/high-risk, worst first
    duplicate_links: int              # total duplicate matches found
    tickets_with_duplicates: tuple[str, ...]

    def to_dict(self) -> dict:
        return {
            "total_tickets": self.total_tickets,
            "by_category": dict(self.by_category),
            "by_severity": dict(self.by_severity),
            "by_queue": dict(self.by_queue),
            "by_owner": dict(self.by_owner),
            "unassigned": list(self.unassigned),
            "needs_approval": list(self.needs_approval),
            "sla_watchlist": list(self.sla_watchlist),
            "duplicate_links": self.duplicate_links,
            "tickets_with_duplicates": list(self.tickets_with_duplicates),
        }

    def to_markdown(self, title: str = "Support shift handover") -> str:
        def counts_line(label: str, counts: dict[str, int]) -> str:
            if not counts:
                return f"- **{label}:** none"
            parts = ", ".join(f"{k} {v}" for k, v in counts.items())
            return f"- **{label}:** {parts}"

        lines = [f"# {title}", "",
                 f"{self.total_tickets} tickets triaged · "
                 f"{len(self.needs_approval)} awaiting human approval · "
                 f"{len(self.unassigned)} unassigned · "
                 f"{len(self.sla_watchlist)} on the SLA watchlist", "",
                 counts_line("Category", self.by_category),
                 counts_line("Severity", self.by_severity),
                 counts_line("Queue", self.by_queue),
                 counts_line("Owner load", self.by_owner), "",
                 "## SLA watchlist (worst first)", ""]
        if self.sla_watchlist:
            lines += ["| Ticket | Severity | Category | Queue | Owner | "
                      "Risk | Remaining |",
                      "|---|---|---|---|---|---|---|"]
            for entry in self.sla_watchlist:
                lines.append(
                    f"| {entry['ticket_id']} | {entry['severity']} "
                    f"| {entry['category']} | {entry['queue']} "
                    f"| {entry['owner_id'] or '—'} "
                    f"| {entry['risk_band']} ({entry['breach_risk']:.2f}) "
                    f"| {entry['remaining_hours']:.1f}h |")
        else:
            lines.append("_Nothing breached or at high SLA risk._")
        lines += ["", "## Needs a human", "",
                  "- Approval pending: "
                  + (", ".join(self.needs_approval) or "none"),
                  "- Unassigned: " + (", ".join(self.unassigned) or "none"),
                  f"- Duplicate links: {self.duplicate_links}"
                  + (f" (on {', '.join(self.tickets_with_duplicates)})"
                     if self.tickets_with_duplicates else ""), ""]
        return "\n".join(lines)


def _sorted_counts(counter: Counter) -> dict[str, int]:
    return dict(sorted(counter.items(), key=lambda kv: (-kv[1], kv[0])))


def shift_digest(results: Sequence[TriageResult],
                 watchlist_bands: tuple[str, ...] = ("breached", "high"),
                 ) -> ShiftDigest:
    """Aggregate triage results into a handover digest.

    ``watchlist_bands`` selects which SLA risk bands make the watchlist
    (default: already breached + high risk).  Severity counts are
    ordered S1..S4 (urgency), every other breakdown by count desc.
    """
    unknown = set(watchlist_bands) - set(_BAND_ORDER)
    if unknown:
        raise ValueError(f"unknown SLA risk bands: {sorted(unknown)}")
    results = list(results)
    severity_counts = Counter(r.classification.severity.value for r in results)
    watchlist = [
        {
            "ticket_id": r.ticket_id,
            "severity": r.classification.severity.value,
            "category": r.classification.category.value,
            "queue": r.routing.queue,
            "owner_id": r.routing.owner_id,
            "risk_band": r.sla.risk_band,
            "breach_risk": round(r.sla.breach_risk, 4),
            "remaining_hours": round(r.sla.remaining_hours, 2),
        }
        for r in results if r.sla.risk_band in watchlist_bands
    ]
    watchlist.sort(key=lambda e: (_BAND_ORDER[e["risk_band"]],
                                  Severity(e["severity"]).rank,
                                  e["remaining_hours"], e["ticket_id"]))
    return ShiftDigest(
        total_tickets=len(results),
        by_category=_sorted_counts(Counter(
            r.classification.category.value for r in results)),
        by_severity={sev.value: severity_counts[sev.value]
                     for sev in Severity if severity_counts[sev.value]},
        by_queue=_sorted_counts(Counter(r.routing.queue for r in results)),
        by_owner=_sorted_counts(Counter(
            r.routing.owner_id for r in results if r.routing.owner_id)),
        unassigned=tuple(sorted(r.ticket_id for r in results
                                if not r.routing.owner_id)),
        needs_approval=tuple(sorted(r.ticket_id for r in results
                                    if r.needs_approval)),
        sla_watchlist=tuple(watchlist),
        duplicate_links=sum(len(r.duplicates) for r in results),
        tickets_with_duplicates=tuple(sorted(
            r.ticket_id for r in results if r.duplicates)),
    )
