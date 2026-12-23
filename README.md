# Support Ticket Triage Copilot

Deterministic, explainable triage for enterprise support queues, built
**from scratch in pure Python** (stdlib only, zero runtime dependencies).
Every ticket gets a category, a severity, an SLA breach-risk score, a
duplicate check, a queue + owner, and a next-best-action plan — with a
**human-approval gate** on anything customer-facing that is risky, and a
full audit trail explaining every decision.

This is a Forward Deployed Engineer-style build: the kind of system you
ship inside a customer's support operation when "the AI said so" is not an
acceptable answer to *why was my ticket routed there?*

> **Honest data note:** all data is synthetic — a seeded generator with
> labelled templates, vague tickets, distractor sentences, paraphrased
> duplicates, and a simulated SLA-outcome model. The metrics below measure
> this pipeline on simulated patterns; they are **not** a claim about
> performance on any real support queue.

## Measured results (synthetic, seed 42, n=400)

From an actual run of `support-triage evaluate --seed 42 --n 400`:

| Metric | Result |
|---|---|
| Category accuracy | **0.9425** |
| Severity accuracy | **0.9075** |
| Duplicate precision / recall (pairwise, threshold 0.72) | **0.881 / 0.894** (66 true pairs) |
| SLA breach-risk AUC | **0.775** |
| SLA precision@25 (top-25 riskiest) | **0.72** (base breach rate 0.452) |

Per-category recall ranges from 0.875 (outage — vague "something is wrong"
tickets hide the category) to 0.98 (billing). 76 tests.

## The business problem

Support queues fail in predictable ways: critical incidents sit behind
password resets, five customers report the same outage as five tickets,
SLA breaches are discovered after the fact, and automation sends a
tone-deaf auto-reply to an enterprise customer mid-incident. Triage is
where those failures are cheapest to prevent — if it is fast, consistent,
and auditable.

## What it does

- **Category + severity classification** — a weighted-lexicon classifier
  (billing, account access, outage, bug, feature request, security,
  integration, how-to) where every point of score traces to a term or
  signal. Severity (S1–S4) combines category base, impact language
  (deduplicated by signal family so "locked out" + "can't log in" don't
  double-count), customer tier, users affected, and reopen count.
  Confidence reflects evidence share, margin over the runner-up, and
  evidence volume.
- **SLA breach-risk scoring** — logistic risk from elapsed fraction of the
  severity's SLA window, queue load, reopens, and tier, with named
  factors. Answers "which tickets should a lead look at first?"
- **Near-duplicate detection** — Jaccard + containment over content
  tokens, returning shared tokens as evidence. Catches the second, third,
  and fifth report of the same incident.
- **Queue/owner routing** — category → queue; owner chosen by skill,
  seniority for S1/S2, and least load; overflow queue when nobody skilled
  has capacity (never silently dropped).
- **Next-best-action + approval gate** — internal actions (assign,
  escalate, link duplicate, create incident) run automatically.
  Customer-facing actions need a human when they move money or
  credentials, touch a security ticket, are S1/S2, follow low-confidence
  classification, or follow repeated reopens. The gate always states why.
- **Audit trail + idempotency** — every step is logged with a sequence
  number; resubmitting a `ticket_id` returns the original result instead
  of double-triaging.
- **Synthetic labelled dataset + evaluation** — category/severity
  accuracy, per-category recall, duplicate precision/recall, SLA-risk AUC
  and precision@k.

## Architecture

```mermaid
flowchart LR
    T[Ticket] --> C[Classify<br/>category + severity]
    C --> D[Duplicate check<br/>token similarity]
    C --> S[SLA breach risk]
    C --> R[Routing<br/>skill / seniority / load]
    D --> A[Next-best-action plan]
    S --> A
    R --> A
    A --> G{Human-approval<br/>gate}
    G -->|internal / routine| AUTO[Auto-execute]
    G -->|risky customer-facing| HUMAN[Human approves]
    C -.-> AUD[(Audit trail)]
    D -.-> AUD
    S -.-> AUD
    R -.-> AUD
    A -.-> AUD
```

## Quickstart

```bash
pip install -e .            # or just use PYTHONPATH=src
support-triage demo                       # triage a synthetic batch (JSON)
support-triage evaluate --seed 42 --n 400 # metrics on synthetic truth
support-triage triage --input examples/tickets.json
support-triage triage --subject "Platform down" \
  --body "Platform down for all users, production, urgent." \
  --tier enterprise --users-affected 500
python examples/quickstart.py             # programmatic API
pytest                                    # 76 tests
```

Python API:

```python
from support_triage import CustomerTier, Ticket, TriageEngine

engine = TriageEngine()
result = engine.triage(
    Ticket("T-1", "Platform down", "Platform down for all users. Urgent.",
           "cust-acme", 1_767_225_600.0,
           tier=CustomerTier.ENTERPRISE, users_affected=800),
    now=1_767_225_600.0 + 3600, queue_load=0.7)
print(result.classification, result.routing, result.actions)
```

## Shift-handover digest

Triage produces a per-ticket queue; a shift handover needs totals
first, then the short watchlist that must not slip. `shift_digest`
aggregates triage results into counts by category / severity (S1→S4)
 / queue / owner load, the SLA watchlist (breached first, then
high-risk, ordered by severity and remaining time), tickets awaiting
human approval, unassigned tickets, and duplicate links — as a
JSON-able dict for systems and a Markdown digest a lead can paste
into the handover channel. It is a pure aggregation of results the
engine already produced, so it can never disagree with the queue it
summarises. The demo digest runs over seeded synthetic tickets.

```bash
support-triage digest --seed 42                  # Markdown handover
support-triage digest --seed 42 --format json    # same digest as JSON
```

```python
from support_triage import TriageEngine, shift_digest
queue = TriageEngine(agents=agents).triage_batch(tickets, now=now)
print(shift_digest(queue).to_markdown())
```

## Design choices

- **Deterministic lexicon over an ML model** — in a customer's support
  org, explainability and zero-infrastructure deployment beat a few points
  of accuracy. The lexicon is data, not code paths, so a support-ops team
  can tune it per product vocabulary.
- **Approval gate, not full autonomy** — the copilot plans; humans approve
  customer-facing risk. This is the deployment pattern that actually gets
  adopted.
- **Signal-family deduplication** — correlated phrases count once, which
  keeps severity calibrated when customers repeat themselves.
- **Epoch-second timestamps** — timezone-free core; callers convert at the
  boundary.
- **Stdlib only** — drops into any customer environment, air-gapped
  included.

## Layout

```
src/support_triage/
  models.py      Ticket, Agent, results, enums
  classify.py    lexicon classifier + severity scoring
  duplicates.py  token-similarity duplicate detection
  sla.py         SLA policy + breach-risk model
  routing.py     queue/owner assignment
  actions.py     next-best-action + approval gate
  engine.py      TriageEngine (audit, idempotency, batch queue)
  synthetic.py   seeded labelled generator
  evaluation.py  accuracy / duplicate P-R / SLA AUC / precision@k
  digest.py      shift-handover digest (counts, SLA watchlist, approvals)
  cli.py         demo | evaluate | triage | digest (JSON/Markdown)
tests/           76 tests
examples/        tickets.json, quickstart.py
```

## License

MIT — see [LICENSE](LICENSE).
