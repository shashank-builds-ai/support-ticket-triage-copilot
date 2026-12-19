import json

import pytest

from support_triage import evaluate, generate_cases, generate_tickets
from support_triage.cli import main, ticket_from_dict


def test_synthetic_is_deterministic():
    a = generate_tickets(seed=42, n=50)
    b = generate_tickets(seed=42, n=50)
    assert [(t.ticket_id, t.subject, t.body) for t in a] == \
           [(t.ticket_id, t.subject, t.body) for t in b]
    c = generate_tickets(seed=43, n=50)
    assert [t.body for t in a] != [t.body for t in c]


def test_synthetic_labels_present():
    cases = generate_cases(seed=42, n=100)
    assert all(c.ticket.true_category is not None for c in cases)
    assert all(c.ticket.true_severity is not None for c in cases)
    assert any(c.ticket.duplicate_of for c in cases)
    assert any(c.ticket.will_breach_sla is not None for c in cases)


def test_evaluation_metrics_are_sane():
    metrics = evaluate(seed=42, n=300)
    assert metrics["n_tickets"] == 300
    assert metrics["category_accuracy"] > 0.85
    assert metrics["severity_accuracy"] > 0.80
    assert metrics["duplicate_precision"] > 0.6
    assert metrics["duplicate_recall"] > 0.5
    assert metrics["sla_risk_auc"] > 0.65
    assert 0.0 <= metrics["sla_precision_at_25"] <= 1.0
    assert set(metrics["per_category_recall"])  # non-empty


def test_evaluation_reproducible():
    assert evaluate(seed=7, n=150) == evaluate(seed=7, n=150)


def test_cli_evaluate(capsys):
    assert main(["evaluate", "--seed", "42", "--n", "80"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["n_tickets"] == 80
    assert "category_accuracy" in payload


def test_cli_demo(capsys):
    assert main(["demo", "--seed", "42"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["tickets_triaged"] == 60
    assert len(payload["top_of_queue"]) == 5


def test_cli_triage_flags(capsys):
    assert main(["triage", "--subject", "Platform down",
                 "--body", "Platform down for all users, production, urgent.",
                 "--tier", "enterprise", "--users-affected", "500"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["classification"]["category"] == "outage"
    assert payload["classification"]["severity"] == "S1"


def test_cli_triage_input_file(capsys, tmp_path):
    path = tmp_path / "tickets.json"
    path.write_text(json.dumps([{
        "ticket_id": "T-9", "subject": "Invoice wrong",
        "body": "Billing invoice charge does not match seat count.",
        "customer_id": "cust-9", "created_at": 1767225600, "tier": "business",
    }]))
    assert main(["triage", "--input", str(path)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload[0]["classification"]["category"] == "billing"


def test_ticket_from_dict_defaults():
    ticket = ticket_from_dict({"ticket_id": "T-1", "subject": "Hi", "body": "there"})
    assert ticket.customer_id == "cust-unknown"
    with pytest.raises(KeyError):
        ticket_from_dict({"subject": "no id"})
