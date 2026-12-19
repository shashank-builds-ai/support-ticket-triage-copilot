"""Seeded synthetic ticket generator with ground-truth labels.

Templates imitate how customers actually write (vague subjects, mixed
signals, the occasional distractor sentence). Labels are the *intended*
category/severity; the classifier has to earn its accuracy. All data is
synthetic — no real customer tickets anywhere in this project.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from .models import Agent, Category, CustomerTier, Severity, Ticket
from .sla import DEFAULT_POLICY

BASE_TS = 1_767_225_600.0  # 2026-01-01T00:00:00Z

# (subject, body) templates per category. {area} is a product area slot.
TEMPLATES: dict[Category, tuple[tuple[str, str], ...]] = {
    Category.BILLING: (
        ("Invoice looks wrong this month",
         "Our invoice shows a higher seat count than we have. Can billing check the charge before renewal?"),
        ("Charged twice for the same plan",
         "We were charged twice on our credit card for the subscription renewal. Please refund the duplicate charge."),
        ("Payment failed but card is valid",
         "The payment failed email arrived again even though our credit card works elsewhere. Billing shows the invoice as unpaid."),
        ("Question about price increase",
         "The renewal invoice has a price increase we were not told about. What changed in our plan upgrade pricing?"),
    ),
    Category.ACCOUNT_ACCESS: (
        ("Locked out of my account",
         "I am locked out and the password reset email never arrives. I cannot log in at all."),
        ("SSO login failing for new hires",
         "SAML SSO sign in fails for new hires with access denied, while existing users get in. Our identity provider config did not change."),
        ("2FA codes rejected",
         "Two factor codes are rejected at login even with the correct time on my phone. MFA worked last week."),
        ("Invite link expired",
         "The invite link for our new admin expired and now account access is blocked for her. Please resend."),
    ),
    Category.OUTAGE: (
        ("Site is down for everyone",
         "The site is down for everyone in our company. Nothing loads and we get service unavailable errors."),
        ("Platform down - 503 everywhere",
         "Platform down since 09:00. All users see 503 and the status page has no update yet."),
        ("Entire team cannot reach the app",
         "The entire team gets timeouts everywhere; the app is unreachable from both offices. Looks like an outage."),
    ),
    Category.BUG: (
        ("Export crashes with stack trace",
         "Exporting the {area} report crashes and shows a stack trace. It worked yesterday, so this looks like a regression."),
        ("Dashboard shows incorrect results",
         "The {area} dashboard shows incorrect results after filtering. The totals do not match the raw data."),
        ("Save button does not save",
         "Editing a {area} record and clicking save does not save; we get an error message and the change is lost."),
        ("App freezes on large files",
         "The app freezes when opening large {area} files and then shows a blank page. Smaller files are fine."),
    ),
    Category.FEATURE_REQUEST: (
        ("Feature request: scheduled exports",
         "Feature request: it would be great if exports could run on a schedule. This is a suggestion, no rush."),
        ("Please add dark mode",
         "Please add dark mode for the {area} screens. An enhancement our whole team would enjoy, minor for now."),
        ("Roadmap question: audit exports",
         "Is export to CSV on the roadmap? A feature request from our compliance team, when you get a chance."),
    ),
    Category.SECURITY: (
        ("Suspicious login alerts",
         "We see suspicious login attempts from unknown locations and one unauthorized access to an admin account. Security needs help now."),
        ("Possible breach - compromised API keys",
         "Our API keys may be compromised after a phishing email. We need a security review and key rotation guidance."),
        ("SOC 2 and encryption questions",
         "For our security review: do you have a SOC 2 report, and what encryption is used at rest? Also GDPR data export request process."),
        ("Vulnerability found in pen test",
         "Our penetration test found a vulnerability in the {area} endpoint. Security team wants a remediation timeline."),
    ),
    Category.INTEGRATION: (
        ("Webhook deliveries failing",
         "Webhook events stopped arriving for our integration. The API returns 429 rate limit errors on retries."),
        ("Salesforce sync failing",
         "The Salesforce connector sync failing since Tuesday; records updated in Salesforce never appear here."),
        ("OAuth token refresh broken in SDK",
         "Our SDK integration fails OAuth token refresh against the REST endpoint. It worked before the last release."),
        ("Slack integration stopped posting",
         "The Slack integration stopped posting alerts. Reconnecting the connector did not help."),
    ),
    Category.HOW_TO: (
        ("How do I set up approval rules?",
         "How do I configure approval rules for the {area} workflow? A guide or tutorial would help."),
        ("Best practice for onboarding a team",
         "What is the best practice for onboarding a new team? How to structure roles and training?"),
        ("How to read the usage report",
         "How to interpret the {area} usage report in the documentation? I cannot find a guide for the new layout."),
    ),
}

_AREAS = ("reporting", "billing", "workflow", "analytics", "admin", "search")
_WORKSPACES = ("acme", "globex", "initech", "umbrella", "stark", "wayne",
               "cyberdyne", "aperture", "hooli", "piedpiper", "vandelay", "genco")
_REGIONS = ("us-east", "us-west", "eu-central", "ap-south", "ca-central", "sa-east")
_REF_PREFIX = ("REQ", "INC", "CASE", "REF", "CHG")
_SURFACES = ("web", "mobile", "desktop", "api", "admin-console", "partner-portal")
_FIRST = ("priya", "marcus", "elena", "david", "aisha", "tom", "nina", "carlos",
          "mei", "jonas", "fatima", "lucas", "ingrid", "ravi", "sofia", "ken")
_LAST = ("sharma", "webb", "petrova", "kim", "haddad", "novak", "larsen",
         "mendez", "chen", "weber", "ali", "silva", "berg", "patel", "rossi", "tanaka")
_DEPTS = ("finance", "operations", "sales", "engineering", "legal", "support",
          "marketing", "procurement", "logistics", "compliance")
_DEVICES = ("windows-laptop", "macbook", "linux-workstation", "ipad", "android-phone",
            "chromebook", "virtual-desktop")
_DISTRACTORS = (
    "Also, our invoice arrived late last month.",
    "Separately, the mobile app felt slow yesterday.",
    "Our admin also asked about SSO settings.",
    "We saw a 429 from the API once last week.",
)


@dataclass(frozen=True)
class SyntheticCase:
    ticket: Ticket
    now: float
    queue_load: float


def default_agents() -> list[Agent]:
    return [
        Agent("agent-ana", frozenset({Category.BILLING, Category.HOW_TO}), 12, 4, senior=True),
        Agent("agent-ben", frozenset({Category.ACCOUNT_ACCESS, Category.SECURITY}), 10, 6, senior=True),
        Agent("agent-cleo", frozenset({Category.OUTAGE, Category.BUG}), 8, 3, senior=True),
        Agent("agent-dev", frozenset({Category.BUG, Category.INTEGRATION}), 12, 9),
        Agent("agent-ema", frozenset({Category.INTEGRATION, Category.HOW_TO}), 12, 2),
        Agent("agent-finn", frozenset({Category.FEATURE_REQUEST, Category.HOW_TO, Category.OTHER}), 15, 5),
        Agent("agent-gia", frozenset({Category.BILLING, Category.ACCOUNT_ACCESS}), 10, 10),
        Agent("agent-hugo", frozenset({Category.SECURITY, Category.OUTAGE}), 8, 1, senior=True),
    ]


def _severity_profile(rng: random.Random, category: Category):
    """Return (true_severity, extra_text, users_affected, tier, reopens)."""
    roll = rng.random()
    if category is Category.OUTAGE:
        return (Severity.S1_CRITICAL,
                " This is production and customers are affected. Urgent.",
                rng.randint(100, 900), CustomerTier.ENTERPRISE, 0)
    if category is Category.SECURITY:
        if roll < 0.45:
            return (Severity.S1_CRITICAL,
                    " Treat as a security breach until proven otherwise. Critical.",
                    rng.randint(20, 400), CustomerTier.ENTERPRISE, 0)
        if roll < 0.8:
            return (Severity.S2_HIGH, " This is urgent for our compliance deadline today.",
                    rng.randint(1, 20), CustomerTier.BUSINESS, 0)
        return (Severity.S3_MEDIUM, "", rng.randint(1, 5), CustomerTier.STANDARD, 0)
    if category in (Category.FEATURE_REQUEST, Category.HOW_TO):
        return (Severity.S4_LOW, "", rng.randint(1, 3),
                rng.choice([CustomerTier.STANDARD, CustomerTier.BUSINESS]), 0)
    if roll < 0.18:
        return (Severity.S2_HIGH,
                " This is urgent: production work is blocked and we have a deadline today.",
                rng.randint(20, 120), rng.choice([CustomerTier.ENTERPRISE, CustomerTier.BUSINESS]),
                rng.randint(0, 2))
    if roll < 0.75:
        return (Severity.S3_MEDIUM, "", rng.randint(1, 15),
                rng.choice([CustomerTier.STANDARD, CustomerTier.BUSINESS]), rng.randint(0, 1))
    return (Severity.S4_LOW, " Minor issue, no rush, we have a workaround.",
            1, CustomerTier.STANDARD, 0)


def generate_cases(seed: int = 42, n: int = 400) -> list[SyntheticCase]:
    rng = random.Random(seed)
    categories = list(TEMPLATES)
    weights = [16, 15, 8, 20, 9, 9, 13, 10]  # sums to 100
    cases: list[SyntheticCase] = []
    originals: list[Ticket] = []

    for i in range(n):
        # ~15% near-duplicates of an earlier ticket.
        if originals and rng.random() < 0.15:
            src = rng.choice(originals)
            subject = rng.choice([src.subject, f"Re: {src.subject}",
                                  src.subject.replace("?", "") + " - still happening"])
            body = src.body
            if rng.random() < 0.35:
                # Paraphrase: drop the reporter-detail sentence entirely.
                parts = body.rsplit(" Reported by ", 1)
                if len(parts) == 2:
                    body = parts[0]
            for old_word, new_word in (("cannot", "can't"), ("shows", "displays"),
                                       ("stopped", "quit"), ("failing", "erroring")):
                if rng.random() < 0.3:
                    body = body.replace(old_word, new_word)
            body = body + rng.choice([
                " Same problem here, any update?",
                " We are seeing this too since this morning.",
                " Following up - still broken for us.",
            ])
            ticket = Ticket(
                ticket_id=f"T-{i:04d}", subject=subject, body=body,
                customer_id=src.customer_id if rng.random() < 0.5 else f"cust-{rng.randint(1, 60):03d}",
                created_at=src.created_at + rng.uniform(600, 7200),
                tier=src.tier, users_affected=src.users_affected,
                reopen_count=src.reopen_count,
                true_category=src.true_category, true_severity=src.true_severity,
                duplicate_of=src.ticket_id,
            )
            age_h = rng.uniform(0.05, 0.9) * DEFAULT_POLICY[src.true_severity]
            cases.append(SyntheticCase(ticket, ticket.created_at + age_h * 3600,
                                       round(rng.uniform(0.2, 0.95), 3)))
            continue

        category = rng.choices(categories, weights=weights)[0]
        subject, body = rng.choice(TEMPLATES[category])
        area = rng.choice(_AREAS)
        subject, body = subject.format(area=area), body.format(area=area)
        severity, extra, users, tier, reopens = _severity_profile(rng, category)
        body += extra
        if rng.random() < 0.06:
            # Vague ticket: customer describes impact, not the problem.
            subject = rng.choice(["Help needed", "Something is wrong", "Please look at this"])
            body = rng.choice([
                "It stopped working for our team this morning and we need it back.",
                "The thing we use every day is not behaving like it did before.",
                "Can someone look at our workspace? Something changed and it is affecting our work.",
            ]) + extra
        body += (f" Workspace {rng.choice(_WORKSPACES)}-{rng.randint(100, 999)}, "
                 f"region {rng.choice(_REGIONS)}, reference "
                 f"{rng.choice(_REF_PREFIX)}-{rng.randint(10000, 99999)}, "
                 f"first seen {rng.randint(0, 23):02d}:{rng.randint(0, 59):02d} "
                 f"on the {rng.choice(_SURFACES)} surface. Reported by "
                 f"{rng.choice(_FIRST)} {rng.choice(_LAST)} from "
                 f"{rng.choice(_DEPTS)} on {rng.choice(_DEVICES)} running "
                 f"build {rng.randint(2, 9)}.{rng.randint(0, 20)}.{rng.randint(0, 9)}.")
        if rng.random() < 0.08:  # distractor sentence from another domain
            body += " " + rng.choice(_DISTRACTORS)
        if rng.random() < 0.05:  # vague subject, signal only in body
            subject = rng.choice(["Help needed", "Question", "Issue with the app", "Urgent"])
        created = BASE_TS + i * rng.uniform(300, 5400)
        ticket = Ticket(
            ticket_id=f"T-{i:04d}", subject=subject, body=body,
            customer_id=f"cust-{rng.randint(1, 60):03d}", created_at=created,
            tier=tier, channel=rng.choice(["email", "portal", "chat", "api"]),
            users_affected=users, reopen_count=reopens, product_area=area,
            true_category=category, true_severity=severity,
        )
        originals.append(ticket)

        # SLA outcome simulation: age at triage + remaining resolution time.
        target = DEFAULT_POLICY[severity]
        age_h = rng.uniform(0.02, 0.95) * target
        queue_load = round(rng.uniform(0.15, 0.98), 3)
        complexity = rng.lognormvariate(-1.15, 0.75)  # median ~0.32 x target
        remaining_h = target * complexity * (0.55 + queue_load) \
            * (1.0 + 0.25 * reopens)
        will_breach = (age_h + remaining_h) > target
        ticket = Ticket(**{**ticket.__dict__, "will_breach_sla": will_breach})
        cases.append(SyntheticCase(ticket, created + age_h * 3600, queue_load))
    return cases


def generate_tickets(seed: int = 42, n: int = 400) -> list[Ticket]:
    return [c.ticket for c in generate_cases(seed, n)]
