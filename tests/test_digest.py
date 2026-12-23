"""Shift-handover digest aggregation over triage results."""
import json

import pytest

from conftest import BASE, make_ticket
from support_triage import (
    Category, Classification, CustomerTier, DuplicateMatch, NextAction,
    ActionKind, RoutingDecision, Severity, SlaAssessment, TriageEngine,
    TriageResult, default_agents, shift_digest,
)
from support_triage.cli import main


def result(ticket_id, category=Category.BUG, severity=Severity.S3_MEDIUM,
           queue="engineering", owner="agent-1", band="low", risk=0.1,
           remaining=10.0, approval=False, duplicates=0):
    return TriageResult(
        ticket_id=ticket_id,
        classification=Classification(category, 0.9, severity, 0.5),
        sla=SlaAssessment(severity, 24.0, 24.0 - remaining, remaining,
                          risk, band),
        routing=RoutingDecision(queue, owner, "test"),
        duplicates=[DuplicateMatch(f"DUP-{i}", 0.9)
                    for i in range(duplicates)],
        actions=[NextAction(ActionKind.AUTO_REPLY, "reply", approval)],
    )


def test_counts_by_category_severity_queue_owner():
    digest = shift_digest([
        result("T-1"), result("T-2"),
        result("T-3", category=Category.BILLING, severity=Severity.S1_CRITICAL,
               queue="billing", owner="agent-2"),
    ])
    assert digest.total_tickets == 3
    assert digest.by_category == {"bug": 2, "billing": 1}
    # Severity ordered by urgency S1..S4, not by count.
    assert list(digest.by_severity) == ["S1", "S3"]
    assert digest.by_queue == {"engineering": 2, "billing": 1}
    assert digest.by_owner == {"agent-1": 2, "agent-2": 1}


def test_watchlist_breached_first_then_severity_then_remaining():
    digest = shift_digest([
        result("T-low", band="low", risk=0.05),
        result("T-high-s3", band="high", risk=0.8, remaining=2.0),
        result("T-breached-s2", band="breached", risk=0.99,
               severity=Severity.S2_HIGH, remaining=-1.0),
        result("T-high-s1", band="high", risk=0.85,
               severity=Severity.S1_CRITICAL, remaining=5.0),
        result("T-medium", band="medium", risk=0.4),
    ])
    assert [e["ticket_id"] for e in digest.sla_watchlist] == [
        "T-breached-s2", "T-high-s1", "T-high-s3"]


def test_approvals_unassigned_and_duplicates_surfaced():
    digest = shift_digest([
        result("T-1", approval=True, duplicates=2),
        result("T-2", owner=None),
        result("T-3", approval=True, owner=None, duplicates=1),
    ])
    assert digest.needs_approval == ("T-1", "T-3")
    assert digest.unassigned == ("T-2", "T-3")
    assert digest.duplicate_links == 3
    assert digest.tickets_with_duplicates == ("T-1", "T-3")
    assert digest.by_owner == {"agent-1": 1}


def test_empty_digest_renders_cleanly():
    digest = shift_digest([])
    assert digest.total_tickets == 0
    assert digest.sla_watchlist == ()
    markdown = digest.to_markdown()
    assert "0 tickets triaged" in markdown
    assert "_Nothing breached or at high SLA risk._" in markdown
    assert digest.to_dict()["by_category"] == {}


def test_custom_watchlist_bands_and_unknown_band_rejected():
    results = [result("T-1", band="medium", risk=0.4),
               result("T-2", band="low", risk=0.1)]
    digest = shift_digest(results, watchlist_bands=("medium", "low"))
    assert [e["ticket_id"] for e in digest.sla_watchlist] == ["T-1", "T-2"]
    with pytest.raises(ValueError):
        shift_digest(results, watchlist_bands=("critical",))


def test_markdown_digest_contains_watchlist_and_human_queues():
    digest = shift_digest([
        result("T-9", band="breached", risk=0.99, remaining=-2.5,
               approval=True, owner=None),
    ])
    markdown = digest.to_markdown(title="Night shift handover")
    assert markdown.startswith("# Night shift handover")
    assert "| T-9 | S3 | bug | engineering | — | breached (0.99) | -2.5h |" \
        in markdown
    assert "- Approval pending: T-9" in markdown
    assert "- Unassigned: T-9" in markdown


def test_digest_matches_engine_batch_output():
    engine = TriageEngine(agents=default_agents())
    tickets = [
        make_ticket("T-1", subject="Platform down",
                    body="Platform down for all users. Production outage, "
                         "customers affected. Urgent.",
                    tier=CustomerTier.ENTERPRISE, users_affected=500),
        make_ticket("T-2", subject="Charged twice",
                    body="Charged twice on our credit card, please refund."),
        make_ticket("T-3", subject="How do I configure approval rules?",
                    body="How do I configure approval rules? A guide or "
                         "tutorial would help. No rush."),
    ]
    results = engine.triage_batch(tickets, now=BASE + 3600, queue_load=0.5)
    digest = shift_digest(results)
    assert digest.total_tickets == 3
    assert sum(digest.by_category.values()) == 3
    assert sum(digest.by_severity.values()) == 3
    assert set(digest.needs_approval) == {
        r.ticket_id for r in results if r.needs_approval}
    assert "T-1" in digest.needs_approval  # S1 customer-facing gate


def test_cli_digest_subcommand(capsys):
    assert main(["digest", "--seed", "42"]) == 0
    markdown = capsys.readouterr().out
    assert markdown.startswith("# Support shift handover")
    assert "synthetic" in markdown.lower()
    assert "## SLA watchlist" in markdown
    assert main(["digest", "--seed", "42", "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["digest"]["total_tickets"] == 60
    assert sum(payload["digest"]["by_category"].values()) == 60
