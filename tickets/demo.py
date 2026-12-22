"""The public demo: made-up people and tickets, and one-click sign-in.

Only active with HELPDESK_DEMO=true. The demo runs on SQLite on a free server whose
disk is wiped at every restart, and `seed_demo` rebuilds the data on start.
"""

from datetime import timedelta

from django.contrib.auth.models import Group, User
from django.db import transaction
from django.utils import timezone

from .models import Comment, Ticket
from .permissions import AGENT_GROUP

# Who the sign-in page offers, by the key used in the URL.
DEMO_USERS = {
    "customer": {"username": "maria", "first_name": "Maria", "last_name": "Lopez", "label": "Maria, a customer"},
    "agent": {"username": "sam", "first_name": "Sam", "last_name": "Okafor", "label": "Sam, a support agent"},
}
_OTHERS = [("jonas", "Jonas", "Weber"), ("aiko", "Aiko", "Tanaka"), ("lena", "Lena", "Novak")]

_TICKETS = [
    # requester, title, description, priority, status, assigned to Sam, age in hours
    (
        "maria",
        "Can't download last month's invoice",
        "The download button on the billing page spins forever. Chrome on Windows.",
        3,
        "in_progress",
        True,
        5,
    ),
    (
        "maria",
        "Add a second admin to our account",
        "Our finance lead, Jonas, needs admin access too.",
        2,
        "waiting",
        True,
        30,
    ),
    (
        "maria",
        "Export of all tickets as CSV?",
        "Is there a way to export everything we've sent you?",
        1,
        "resolved",
        True,
        72,
    ),
    ("jonas", "Password reset email never arrives", "Tried three times; nothing in spam either.", 4, "open", False, 1),
    (
        "aiko",
        "Wrong time zone on scheduled reports",
        "Reports arrive at 3 am instead of 9 am Tokyo time.",
        2,
        "open",
        False,
        8,
    ),
    (
        "lena",
        "Mobile app crashes when attaching a photo",
        "Android 16, Pixel 9. Happens every time.",
        3,
        "in_progress",
        True,
        20,
    ),
    (
        "jonas",
        "Change the company name on invoices",
        "We rebranded from Weber Tools to Weber & Co.",
        1,
        "closed",
        True,
        200,
    ),
]

_COMMENTS = {
    "Can't download last month's invoice": [
        (
            "sam",
            "Thanks Maria, I can reproduce it. Our billing service times out for invoices with over 200 lines.",
            False,
        ),
        ("sam", "Engineering ticket BILL-482 opened; workaround is the CSV export.", True),
    ],
    "Add a second admin to our account": [
        ("sam", "Happy to. Could you confirm Jonas's email address?", False),
    ],
    "Export of all tickets as CSV?": [
        ("sam", "Yes: Settings, then Data, then Export. It takes about a minute.", False),
        ("maria", "Found it, thank you!", False),
    ],
}


def _user(username: str, first: str, last: str) -> User:
    user = User.objects.create_user(username, first_name=first, last_name=last)
    user.set_unusable_password()  # demo people sign in through the demo buttons only
    user.save()
    return user


@transaction.atomic
def seed() -> None:
    """Deletes every ticket and demo person, then loads the demo data."""
    Comment.objects.all().delete()
    Ticket.objects.all().delete()
    names = [u["username"] for u in DEMO_USERS.values()] + [o[0] for o in _OTHERS]
    User.objects.filter(username__in=names).delete()

    agents, _ = Group.objects.get_or_create(name=AGENT_GROUP)
    people = {}
    for u in DEMO_USERS.values():
        people[u["username"]] = _user(u["username"], u["first_name"], u["last_name"])
    for username, first, last in _OTHERS:
        people[username] = _user(username, first, last)
    people["sam"].groups.add(agents)

    now = timezone.now()
    for requester, title, description, priority, status, assigned, hours in _TICKETS:
        ticket = Ticket.objects.create(
            title=title,
            description=description,
            priority=priority,
            status=status,
            requester=people[requester],
            assignee=people["sam"] if assigned else None,
            resolved_at=now - timedelta(hours=hours / 2) if status in ("resolved", "closed") else None,
        )
        Ticket.objects.filter(pk=ticket.pk).update(created_at=now - timedelta(hours=hours))
        for i, (author, body, internal) in enumerate(_COMMENTS.get(title, [])):
            comment = Comment.objects.create(ticket=ticket, author=people[author], body=body, internal=internal)
            Comment.objects.filter(pk=comment.pk).update(
                created_at=now - timedelta(hours=hours) + timedelta(minutes=20 * (i + 1))
            )
