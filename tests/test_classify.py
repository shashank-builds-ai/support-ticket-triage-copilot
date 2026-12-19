import pytest

from conftest import make_ticket
from support_triage import Category, CustomerTier, Severity, classify, severity_from_score
from support_triage.classify import category_scores, content_tokens, tokenize


@pytest.mark.parametrize("subject,body,expected", [
    ("Invoice wrong", "Our invoice charge is higher than the seat count on the plan.", Category.BILLING),
    ("Locked out", "I am locked out and cannot log in; password reset never arrives.", Category.ACCOUNT_ACCESS),
    ("Site is down", "Site is down for everyone, service unavailable, nothing loads.", Category.OUTAGE),
    ("Export crashes", "Export crashes with a stack trace; it worked yesterday.", Category.BUG),
    ("Feature request", "Feature request: please add scheduled exports, a suggestion.", Category.FEATURE_REQUEST),
    ("Suspicious login", "Suspicious login and unauthorized access; security breach suspected.", Category.SECURITY),
    ("Webhook failing", "Webhook integration failing; API returns 429 rate limit.", Category.INTEGRATION),
    ("How do I configure roles?", "How do I configure roles? A tutorial or guide would help.", Category.HOW_TO),
])
def test_category_classification(subject, body, expected):
    assert classify(make_ticket(subject=subject, body=body)).category is expected


def test_vague_ticket_is_other_with_low_confidence():
    result = classify(make_ticket(subject="Help", body="Something changed, please look."))
    assert result.category is Category.OTHER
    assert result.category_confidence < 0.55


def test_confidence_higher_with_more_evidence():
    weak = classify(make_ticket(subject="Invoice", body="invoice"))
    strong = classify(make_ticket(
        subject="Invoice charged twice, refund please",
        body="Charged twice on our credit card; billing invoice shows the duplicate charge."))
    assert strong.category_confidence > weak.category_confidence
    assert strong.category is Category.BILLING


def test_outage_enterprise_is_s1():
    result = classify(make_ticket(
        subject="Platform down", body="Platform down for all users. Production, customers are affected. Urgent.",
        tier=CustomerTier.ENTERPRISE, users_affected=500))
    assert result.severity is Severity.S1_CRITICAL


def test_feature_request_is_s4():
    result = classify(make_ticket(
        subject="Feature request: dark mode",
        body="Feature request, minor, no rush, when you get a chance."))
    assert result.severity is Severity.S4_LOW


def test_how_to_is_s4():
    result = classify(make_ticket(subject="How do I set up roles?",
                                  body="How do I set up roles? No rush."))
    assert result.severity is Severity.S4_LOW


def test_blocked_production_bug_is_s2():
    result = classify(make_ticket(
        subject="Export crashes", tier=CustomerTier.BUSINESS, users_affected=40,
        body="Export crashes with a stack trace. Urgent: production work is blocked, deadline today."))
    assert result.severity is Severity.S2_HIGH


def test_plain_bug_is_s3():
    assert classify(make_ticket()).severity is Severity.S3_MEDIUM


def test_severity_signals_not_double_counted():
    # "locked out" + "cannot log in" are the same signal family.
    result = classify(make_ticket(subject="Locked out",
                                  body="Locked out, cannot log in at all."))
    access = [s for s in result.signals if s.startswith("access_blocked")]
    assert len(access) == 1


def test_reopens_and_tier_raise_severity_score():
    base = classify(make_ticket())
    escalated = classify(make_ticket(tier=CustomerTier.ENTERPRISE, reopen_count=3,
                                     users_affected=150))
    assert escalated.severity_score > base.severity_score


def test_workaround_lowers_severity_score():
    plain = classify(make_ticket())
    workaround = classify(make_ticket(
        body="Exporting crashes with a stack trace. Minor, no rush, we have a workaround."))
    assert workaround.severity_score < plain.severity_score


@pytest.mark.parametrize("score,expected", [
    (200, Severity.S1_CRITICAL), (85, Severity.S1_CRITICAL),
    (84, Severity.S2_HIGH), (40, Severity.S2_HIGH),
    (39, Severity.S3_MEDIUM), (18, Severity.S3_MEDIUM),
    (17, Severity.S4_LOW), (-10, Severity.S4_LOW),
])
def test_severity_thresholds(score, expected):
    assert severity_from_score(score) is expected


def test_tokenize_and_content_tokens():
    assert tokenize("Hello, WORLD! 503") == ["hello", "world", "503"]
    assert "the" not in content_tokens("the export crashes")


def test_category_scores_only_positive():
    scores = category_scores("invoice billing charge")
    assert scores[Category.BILLING] > 0
    assert all(v > 0 for v in scores.values())


def test_ticket_validation():
    with pytest.raises(ValueError):
        make_ticket(ticket_id=" ")
    with pytest.raises(ValueError):
        make_ticket(subject="", body="")
    with pytest.raises(ValueError):
        make_ticket(users_affected=-1)
