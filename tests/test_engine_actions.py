import json

from conftest import BASE, make_ticket
from support_triage import (ActionKind, CustomerTier, TriageEngine)


def kinds(result):
    return {a.kind for a in result.actions}


def test_outage_creates_incident_and_pages_oncall():
    engine = TriageEngine()
    result = engine.triage(make_ticket(
        subject="Platform down", tier=CustomerTier.ENTERPRISE, users_affected=600,
        body="Platform down for all users. Production, customers are affected. Urgent."),
        now=BASE + 600)
    assert ActionKind.CREATE_INCIDENT in kinds(result)
    assert ActionKind.ESCALATE_ONCALL in kinds(result)
    assert ActionKind.SEND_STATUS_UPDATE in kinds(result)
    assert result.routing.queue == "incident-response"


def test_customer_facing_action_on_s1_needs_approval():
    engine = TriageEngine()
    result = engine.triage(make_ticket(
        subject="Platform down", tier=CustomerTier.ENTERPRISE, users_affected=600,
        body="Platform down for all users. Production, customers are affected. Urgent."),
        now=BASE + 600)
    status = [a for a in result.actions if a.kind is ActionKind.SEND_STATUS_UPDATE][0]
    assert status.requires_human_approval and status.approval_reason
    assert result.needs_approval
    internal = [a for a in result.actions if not a.customer_facing]
    assert all(not a.requires_human_approval for a in internal)


def test_routine_how_to_auto_reply_without_approval():
    engine = TriageEngine()
    result = engine.triage(make_ticket(
        subject="How do I configure approval rules?",
        body="How do I configure approval rules? A guide or tutorial would help. No rush."),
        now=BASE + 600)
    assert ActionKind.AUTO_REPLY in kinds(result)
    assert not result.needs_approval


def test_refund_always_needs_approval():
    engine = TriageEngine()
    result = engine.triage(make_ticket(
        subject="Charged twice", body="Charged twice on our credit card, please refund."),
        now=BASE + 600)
    refund = [a for a in result.actions if a.kind is ActionKind.ISSUE_REFUND][0]
    assert refund.requires_human_approval


def test_credential_reset_needs_approval():
    engine = TriageEngine()
    result = engine.triage(make_ticket(
        subject="Locked out", body="Locked out, cannot log in, password reset fails."),
        now=BASE + 600)
    reset = [a for a in result.actions if a.kind is ActionKind.RESET_CREDENTIALS]
    assert reset and reset[0].requires_human_approval


def test_security_ticket_customer_contact_needs_approval():
    engine = TriageEngine()
    result = engine.triage(make_ticket(
        subject="SOC 2 questions",
        body="Security review: SOC 2 report and encryption details, GDPR process."),
        now=BASE + 600)
    customer = [a for a in result.actions if a.customer_facing]
    assert customer and all(a.requires_human_approval for a in customer)


def test_low_confidence_requests_info_with_approval():
    engine = TriageEngine()
    result = engine.triage(make_ticket(subject="Help", body="Something changed."),
                           now=BASE + 600)
    assert ActionKind.REQUEST_INFO in kinds(result)
    assert result.needs_approval


def test_duplicate_linked_in_batch():
    engine = TriageEngine()
    a = make_ticket("T-1")
    b = make_ticket("T-2", body=a.body + " Same problem here, any update?")
    results = engine.triage_batch([a, b], now=BASE + 3600)
    by_id = {r.ticket_id: r for r in results}
    assert by_id["T-2"].duplicates
    assert ActionKind.LINK_DUPLICATE in kinds(by_id["T-2"])


def test_audit_trail_records_every_step():
    engine = TriageEngine()
    result = engine.triage(make_ticket(), now=BASE + 600)
    events = [e.event for e in result.audit]
    assert events[0] == "classified"
    assert "sla_assessed" in events and "routed" in events
    assert "action_planned" in events
    sequences = [e.sequence for e in engine.audit_log]
    assert sequences == sorted(sequences) == list(range(1, len(sequences) + 1))


def test_resubmission_is_idempotent():
    engine = TriageEngine()
    first = engine.triage(make_ticket(), now=BASE + 600)
    audit_len = len(engine.audit_log)
    second = engine.triage(make_ticket(), now=BASE + 1200)
    assert second.classification == first.classification
    assert len(engine.audit_log) == audit_len + 1  # only the ignore note
    assert engine.audit_log[-1].event == "duplicate_submission_ignored"


def test_batch_sorted_by_severity_then_risk():
    engine = TriageEngine()
    low = make_ticket("T-low", subject="How do I configure roles?",
                      body="How do I configure roles? Guide please, no rush.")
    crit = make_ticket("T-crit", subject="Platform down",
                       tier=CustomerTier.ENTERPRISE, users_affected=900,
                       body="Platform down for all users. Production, urgent.")
    results = engine.triage_batch([low, crit], now=BASE + 3600)
    assert results[0].ticket_id == "T-crit"


def test_high_sla_risk_escalates():
    engine = TriageEngine()
    result = engine.triage(make_ticket(), now=BASE + 47 * 3600, queue_load=0.95)
    assert result.sla.risk_band in ("high", "breached")
    assert ActionKind.ESCALATE_ONCALL in kinds(result)


def test_result_is_json_serialisable():
    engine = TriageEngine()
    payload = engine.triage(make_ticket(), now=BASE + 600).to_dict()
    text = json.dumps(payload)
    assert json.loads(text)["ticket_id"] == "T-1"
