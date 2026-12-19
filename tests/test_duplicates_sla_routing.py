import pytest

from conftest import BASE, make_ticket
from support_triage import (Agent, Category, CustomerTier, Severity, assess_sla,
                            find_duplicates, route, similarity, token_set)
from support_triage.classify import classify


def test_identical_tickets_are_duplicates():
    a = make_ticket("T-1")
    b = make_ticket("T-2", body=a.body + " Same here, any update?")
    matches = find_duplicates(b, [a])
    assert matches and matches[0].ticket_id == "T-1"
    assert matches[0].similarity > 0.72
    assert matches[0].shared_tokens


def test_unrelated_tickets_not_duplicates():
    a = make_ticket("T-1")
    b = make_ticket("T-2", subject="Invoice question",
                    body="Our billing invoice seat count looks wrong this month.")
    assert find_duplicates(b, [a]) == []


def test_duplicate_search_excludes_self():
    a = make_ticket("T-1")
    assert find_duplicates(a, [a]) == []


def test_same_customer_only_filter():
    a = make_ticket("T-1", customer_id="cust-1")
    b = make_ticket("T-2", customer_id="cust-2")
    assert find_duplicates(b, [a], same_customer_only=True) == []
    assert find_duplicates(b, [a], same_customer_only=False)


def test_similarity_bounds_and_empty():
    assert similarity(frozenset(), frozenset({"x"})) == 0.0
    assert similarity(frozenset({"a", "b"}), frozenset({"a", "b"})) == 1.0
    assert similarity(frozenset({"a"}), frozenset({"b"})) == 0.0


def test_threshold_validation():
    with pytest.raises(ValueError):
        find_duplicates(make_ticket(), [], threshold=0)
    with pytest.raises(ValueError):
        find_duplicates(make_ticket(), [], threshold=1.5)


def test_token_set_ignores_stopwords():
    tokens = token_set(make_ticket(subject="The export", body="the crashes"))
    assert "the" not in tokens and "export" in tokens


def test_sla_risk_rises_with_elapsed_time():
    t = make_ticket()
    early = assess_sla(t, Severity.S3_MEDIUM, BASE + 3600)
    late = assess_sla(t, Severity.S3_MEDIUM, BASE + 40 * 3600)
    assert late.breach_risk > early.breach_risk
    assert late.remaining_hours < early.remaining_hours


def test_sla_breached_band_after_target():
    sla = assess_sla(make_ticket(), Severity.S1_CRITICAL, BASE + 10 * 3600)
    assert sla.risk_band == "breached"
    assert sla.breach_risk >= 0.99
    assert sla.remaining_hours < 0


def test_sla_risk_rises_with_queue_load_and_reopens():
    t = make_ticket()
    calm = assess_sla(t, Severity.S3_MEDIUM, BASE + 20 * 3600, queue_load=0.1)
    busy = assess_sla(t, Severity.S3_MEDIUM, BASE + 20 * 3600, queue_load=0.95)
    assert busy.breach_risk > calm.breach_risk
    reopened = assess_sla(make_ticket(reopen_count=3), Severity.S3_MEDIUM,
                          BASE + 20 * 3600, queue_load=0.1)
    assert reopened.breach_risk > calm.breach_risk


def test_sla_enterprise_tier_higher_risk():
    std = assess_sla(make_ticket(), Severity.S3_MEDIUM, BASE + 20 * 3600)
    ent = assess_sla(make_ticket(tier=CustomerTier.ENTERPRISE),
                     Severity.S3_MEDIUM, BASE + 20 * 3600)
    assert ent.breach_risk > std.breach_risk


def test_sla_custom_policy_and_load_validation():
    sla = assess_sla(make_ticket(), Severity.S3_MEDIUM, BASE + 3600,
                     policy={Severity.S3_MEDIUM: 2.0})
    assert sla.target_hours == 2.0
    with pytest.raises(ValueError):
        assess_sla(make_ticket(), Severity.S3_MEDIUM, BASE, queue_load=1.5)


def _classification(subject, body, **kw):
    return classify(make_ticket(subject=subject, body=body, **kw))


def test_routing_picks_least_loaded_skilled_agent():
    agents = [
        Agent("busy", frozenset({Category.BUG}), 10, 9),
        Agent("free", frozenset({Category.BUG}), 10, 1),
        Agent("wrong-skill", frozenset({Category.BILLING}), 10, 0),
    ]
    decision = route(_classification("Export crashes", "crashes with stack trace"), agents)
    assert decision.owner_id == "free"
    assert decision.queue == "product-support"


def test_routing_prefers_senior_for_high_severity():
    agents = [
        Agent("junior-free", frozenset({Category.OUTAGE}), 10, 0),
        Agent("senior-busy", frozenset({Category.OUTAGE}), 10, 8, senior=True),
    ]
    decision = route(_classification(
        "Platform down", "Platform down for all users, production, urgent.",
        tier=CustomerTier.ENTERPRISE, users_affected=500), agents)
    assert decision.owner_id == "senior-busy"
    assert decision.queue == "incident-response"


def test_routing_overflow_when_no_capacity():
    agents = [Agent("full", frozenset({Category.BUG}), 5, 5),
              Agent("off", frozenset({Category.BUG}), 5, 0, on_shift=False)]
    decision = route(_classification("Export crashes", "crashes stack trace"), agents)
    assert decision.owner_id is None
    assert decision.queue == "triage-overflow"


def test_routing_overflow_when_no_skill():
    decision = route(_classification("Invoice", "billing invoice charge"),
                     [Agent("a", frozenset({Category.BUG}), 5, 0)])
    assert decision.owner_id is None


def test_agent_validation_and_load():
    with pytest.raises(ValueError):
        Agent("a", frozenset(), capacity=0)
    agent = Agent("a", frozenset({Category.BUG}), 10, 5)
    assert agent.load_ratio == 0.5 and agent.available
    assert not Agent("b", frozenset(), 5, 5).available
