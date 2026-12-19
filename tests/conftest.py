import pytest

from support_triage import CustomerTier, Ticket

BASE = 1_767_225_600.0


def make_ticket(ticket_id="T-1", subject="Export crashes",
                body="Exporting crashes with a stack trace and an error message.",
                customer_id="cust-1", created_at=BASE,
                tier=CustomerTier.STANDARD, users_affected=1, reopen_count=0):
    return Ticket(ticket_id, subject, body, customer_id, created_at,
                  tier=tier, users_affected=users_affected,
                  reopen_count=reopen_count)


@pytest.fixture()
def ticket():
    return make_ticket()
