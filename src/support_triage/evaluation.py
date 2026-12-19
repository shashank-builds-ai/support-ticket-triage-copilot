"""Evaluation against the synthetic ground truth."""
from __future__ import annotations

from collections import Counter, defaultdict

from .classify import classify
from .duplicates import DEFAULT_THRESHOLD, similarity, token_set
from .models import Category
from .sla import assess_sla
from .synthetic import SyntheticCase, generate_cases


def _auc(scores: list[float], labels: list[bool]) -> float:
    """Mann-Whitney AUC with tie handling; 0.5 if a class is absent."""
    pos = [s for s, y in zip(scores, labels) if y]
    neg = [s for s, y in zip(scores, labels) if not y]
    if not pos or not neg:
        return 0.5
    wins = 0.0
    for p in pos:
        for q in neg:
            wins += 1.0 if p > q else 0.5 if p == q else 0.0
    return wins / (len(pos) * len(neg))


def evaluate(cases: list[SyntheticCase] | None = None,
             seed: int = 42, n: int = 400,
             duplicate_threshold: float = DEFAULT_THRESHOLD,
             precision_k: int = 25) -> dict:
    cases = cases if cases is not None else generate_cases(seed, n)
    tickets = [c.ticket for c in cases]

    cat_correct = sev_correct = 0
    per_category_total: Counter = Counter()
    per_category_correct: Counter = Counter()
    risk_scores: list[float] = []
    breach_labels: list[bool] = []

    for case in cases:
        t = case.ticket
        result = classify(t)
        if t.true_category is not None:
            per_category_total[t.true_category] += 1
            if result.category is t.true_category:
                cat_correct += 1
                per_category_correct[t.true_category] += 1
        if t.true_severity is not None and result.severity is t.true_severity:
            sev_correct += 1
        if t.will_breach_sla is not None:
            sla = assess_sla(t, result.severity, case.now, case.queue_load)
            risk_scores.append(sla.breach_risk)
            breach_labels.append(t.will_breach_sla)

    # Duplicate pairs: ground truth clusters share a root original.
    root: dict[str, str] = {}
    for t in tickets:
        root[t.ticket_id] = root.get(t.duplicate_of, t.duplicate_of) \
            if t.duplicate_of else t.ticket_id
    true_pairs: set[frozenset[str]] = set()
    by_root: dict[str, list[str]] = defaultdict(list)
    for t in tickets:
        by_root[root[t.ticket_id]].append(t.ticket_id)
    for members in by_root.values():
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                true_pairs.add(frozenset((members[i], members[j])))

    predicted_pairs: set[frozenset[str]] = set()
    sets = {t.ticket_id: token_set(t) for t in tickets}
    for i, a in enumerate(tickets):
        for b in tickets[i + 1:]:
            if similarity(sets[a.ticket_id], sets[b.ticket_id]) >= duplicate_threshold:
                predicted_pairs.add(frozenset((a.ticket_id, b.ticket_id)))

    tp = len(true_pairs & predicted_pairs)
    dup_precision = tp / len(predicted_pairs) if predicted_pairs else 1.0
    dup_recall = tp / len(true_pairs) if true_pairs else 1.0

    k = min(precision_k, len(risk_scores)) if risk_scores else 0
    ranked = sorted(zip(risk_scores, breach_labels), key=lambda x: -x[0])
    precision_at_k = (sum(1 for _, y in ranked[:k] if y) / k) if k else 0.0

    labelled = sum(per_category_total.values())
    return {
        "n_tickets": len(tickets),
        "category_accuracy": round(cat_correct / labelled, 4) if labelled else 0.0,
        "severity_accuracy": round(sev_correct / labelled, 4) if labelled else 0.0,
        "per_category_recall": {
            c.value: round(per_category_correct[c] / per_category_total[c], 4)
            for c in Category if per_category_total[c]
        },
        "duplicate_precision": round(dup_precision, 4),
        "duplicate_recall": round(dup_recall, 4),
        "duplicate_pairs_true": len(true_pairs),
        "duplicate_pairs_predicted": len(predicted_pairs),
        "duplicate_threshold": duplicate_threshold,
        "sla_breach_rate": round(sum(breach_labels) / len(breach_labels), 4)
        if breach_labels else 0.0,
        "sla_risk_auc": round(_auc(risk_scores, breach_labels), 4),
        f"sla_precision_at_{k}": round(precision_at_k, 4),
    }
