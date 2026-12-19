"""Near-duplicate detection via token-set similarity.

Jaccard over content tokens, blended with containment (a short ticket that
is almost entirely inside a long incident thread is still a duplicate).
Deterministic and explainable: shared tokens are returned as evidence.
"""
from __future__ import annotations

from .classify import content_tokens
from .models import DuplicateMatch, Ticket

DEFAULT_THRESHOLD = 0.72


def token_set(ticket: Ticket) -> frozenset[str]:
    # Subject tokens are the strongest duplicate signal; weight by including
    # them, body adds context.
    return frozenset(content_tokens(ticket.subject) + content_tokens(ticket.body))


def similarity(a: frozenset[str], b: frozenset[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    if inter == 0:
        return 0.0
    jaccard = inter / len(a | b)
    containment = inter / min(len(a), len(b))
    return 0.7 * jaccard + 0.3 * containment


def find_duplicates(
    ticket: Ticket,
    candidates: list[Ticket],
    threshold: float = DEFAULT_THRESHOLD,
    same_customer_only: bool = False,
    limit: int = 5,
) -> list[DuplicateMatch]:
    if not 0.0 < threshold <= 1.0:
        raise ValueError("threshold must be in (0, 1]")
    mine = token_set(ticket)
    matches: list[DuplicateMatch] = []
    for other in candidates:
        if other.ticket_id == ticket.ticket_id:
            continue
        if same_customer_only and other.customer_id != ticket.customer_id:
            continue
        theirs = token_set(other)
        sim = similarity(mine, theirs)
        if sim >= threshold:
            shared = tuple(sorted(mine & theirs))[:12]
            matches.append(DuplicateMatch(other.ticket_id, sim, shared))
    matches.sort(key=lambda m: (-m.similarity, m.ticket_id))
    return matches[:limit]
