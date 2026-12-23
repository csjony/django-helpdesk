"""The public demo: Lumen Notes' support desk, with made-up customers, agents and six weeks of tickets.

Only active with HELPDESK_DEMO=true. The demo runs on SQLite on a free server whose disk is wiped at
every restart, and `seed_demo` rebuilds the data on start, around the moment the server starts.
"""

import random
from datetime import timedelta

from django.contrib.auth.models import Group, User
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from .models import Article, Category, Comment, Event, Macro, Ticket
from .permissions import AGENT_GROUP

# Who the sign-in page offers, by the key used in the URL.
DEMO_USERS = {
    "customer": {
        "username": "maria",
        "first_name": "Maria",
        "last_name": "Lopez",
        "about": "Customer · 4 tickets",
        "label": "Maria, a customer",
    },
    "agent": {
        "username": "sam",
        "first_name": "Sam",
        "last_name": "Okafor",
        "about": "Support agent",
        "label": "Sam, a support agent",
    },
    "lead": {
        "username": "priya",
        "first_name": "Priya",
        "last_name": "Raman",
        "about": "Support agent",
        "label": "Priya, a support agent",
    },
}
AGENTS = [
    ("sam", "Sam", "Okafor"),
    ("priya", "Priya", "Raman"),
    ("diego", "Diego", "Alvarez"),
    ("hana", "Hana", "Sato"),
]
CUSTOMERS = [
    ("maria", "Maria", "Lopez"),
    ("jonas", "Jonas", "Weber"),
    ("aiko", "Aiko", "Tanaka"),
    ("lena", "Lena", "Novak"),
    ("tom", "Tom", "Becker"),
    ("grace", "Grace", "Liu"),
    ("omar", "Omar", "Haddad"),
    ("chloe", "Chloe", "Martin"),
    ("noah", "Noah", "Smith"),
    ("emma", "Emma", "Larsen"),
    ("yusuf", "Yusuf", "Demir"),
    ("clara", "Clara", "Hoffmann"),
    ("leo", "Leo", "Schmidt"),
    ("ines", "Ines", "Costa"),
    ("felix", "Felix", "Braun"),
    ("mia", "Mia", "Wagner"),
    ("arjun", "Arjun", "Mehta"),
    ("sofia", "Sofia", "Bianchi"),
    ("daniel", "Daniel", "Okoro"),
    ("hannah", "Hannah", "Kim"),
    ("lucas", "Lucas", "Moreau"),
    ("zara", "Zara", "Ahmed"),
    ("ben", "Ben", "Carter"),
    ("nina", "Nina", "Kowalski"),
    ("mateo", "Mateo", "Garcia"),
    ("elif", "Elif", "Yilmaz"),
    ("kai", "Kai", "Fischer"),
    ("ana", "Ana", "Lima"),
]

CATEGORIES = [
    ("Billing", "billing", "#e07b00"),
    ("Sync and data", "sync", "#1d5fd1"),
    ("Account and sign-in", "account", "#7a3fc4"),
    ("Mobile apps", "mobile", "#13774a"),
    ("Feature requests", "ideas", "#d63384"),
]

# Per topic: (subject, what the customer wrote, the agent's answer)
PROBLEMS = {
    "billing": [
        (
            "Charged twice this month",
            "I see two charges of $12 on my card for December. Can you refund one?",
            "You're right, the renewal ran twice after a card retry. I've refunded the second charge; it shows on your card within 5 working days.",
        ),
        (
            "Invoice needs our company address",
            "Our accountant needs the company name and address on invoices.",
            "You can add them under Settings, Billing, Invoice details. New invoices pick them up, and I've regenerated December's for you.",
        ),
        (
            "Switch from monthly to yearly",
            "How do I move to the yearly plan and what happens to this month?",
            "Settings, Plan, Switch to yearly. We credit the rest of this month against the first year, so you never pay twice.",
        ),
        (
            "Cancel my subscription",
            "Please cancel at the end of the period, we're moving to another tool.",
            "Done: your plan ends on the renewal date and nothing more will be charged. Your notes stay exportable for 90 days.",
        ),
        (
            "Student discount",
            "Do you offer a discount for students?",
            "Yes, 50% with a university e-mail. I've applied it to your account from the next invoice.",
        ),
    ],
    "sync": [
        (
            "Notes not syncing between devices",
            "Edits on my laptop don't show on my phone since this morning.",
            "Thanks for the logs. A stuck sync token on the phone was the cause; signing out and in again on the phone refreshes it.",
        ),
        (
            "Lost a note after editing offline",
            "I edited a note on the train and now the change is gone.",
            "Offline edits go to a conflict copy when the same note changed elsewhere. You'll find it in Trash, Conflicts, and you can restore it from there.",
        ),
        (
            "Import from another app fails at 80%",
            "The import of 4,000 notes stops at 80% every time.",
            "One of the files had a 30 MB attachment, above the import limit. I've raised the limit for your account; please run the import again.",
        ),
        (
            "Export all notes as Markdown",
            "Is there a way to export everything as Markdown files?",
            "Settings, Data, Export, then choose Markdown. You'll get a zip with one file per note and the folders kept.",
        ),
        (
            "Search doesn't find older notes",
            "Search only finds notes from this year.",
            "Older notes were waiting to be indexed after the migration. I've started a full reindex; give it about an hour.",
        ),
    ],
    "account": [
        (
            "Password reset e-mail never arrives",
            "Tried three times, nothing in spam either.",
            "Your company's mail filter was blocking us. I've sent the reset link from our backup sender; it should be there now.",
        ),
        (
            "Add a second admin to our team",
            "Our finance lead needs admin access too.",
            "Admins can add others under Team, Members, Make admin. I've done it for the address you sent.",
        ),
        (
            "Two-factor codes rejected",
            "My authenticator codes are always rejected.",
            "The clock on your phone was 3 minutes off, which breaks codes. Turning on automatic time fixes it.",
        ),
        (
            "Change the e-mail on my account",
            "I've moved to a new job and need to change my sign-in e-mail.",
            "Settings, Account, E-mail. We send a confirmation to the new address and switch once you click it.",
        ),
        (
            "Single sign-on for our team",
            "Can we sign in with our company's Google accounts?",
            "Yes, on the Team plan: Team, Security, Single sign-on. I've sent the setup guide to your admin.",
        ),
    ],
    "mobile": [
        (
            "Android app crashes when attaching a photo",
            "Pixel 9, Android 16. Every time I attach a photo the app closes.",
            "We found it: photos over 50 megapixels crashed the resize step. Version 8.4.2, out today, fixes it.",
        ),
        (
            "Widget doesn't update on iPhone",
            "The home screen widget shows notes from last week.",
            "iOS limits how often widgets refresh. Opening the app once forces an update; 8.4.2 also refreshes after each sync.",
        ),
        (
            "Dark mode text hard to read",
            "Grey text on dark grey is hard to read in the iOS app.",
            "Agreed. Settings, Appearance, High contrast makes it much clearer, and we're raising the default contrast next release.",
        ),
        (
            "App asks me to sign in every day",
            "The Android app signs me out every morning.",
            "Battery saver was clearing the app's data. Excluding Lumen Notes from battery optimisation keeps you signed in.",
        ),
    ],
    "ideas": [
        (
            "Shared notebooks with read-only access",
            "We'd like to share a notebook with clients without letting them edit.",
            "Great idea, and you're not alone. I've added your vote; read-only sharing is on the roadmap for Q1.",
        ),
        (
            "Calendar view for notes with dates",
            "A calendar view would help me plan.",
            "Thanks! I've passed it to the product team with your use case.",
        ),
        (
            "Export to PDF with page numbers",
            "PDF export works but page numbers would help for printing.",
            "Added to our list. For now, printing to PDF from the desktop app adds page numbers.",
        ),
    ],
}

MACROS = [
    (
        "Ask for more details",
        "Hi {name},\n\nThanks for getting in touch. Could you tell me which device and app version you're using, and roughly when it started? A screenshot helps a lot.\n\nThanks!",
        "waiting",
    ),
    (
        "Fixed in the latest version",
        "Hi {name},\n\nGood news: this is fixed in the latest version. Please update the app and let me know if you still see it.",
        "resolved",
    ),
    (
        "Refund issued",
        "Hi {name},\n\nI've issued the refund. It shows on your statement within 5 working days, depending on your bank.",
        "resolved",
    ),
    (
        "Passed to engineering",
        "Hi {name},\n\nI've reproduced this and passed it to our engineers with your details. I'll update you here as soon as there's news.",
        "in_progress",
    ),
    (
        "Feature request logged",
        "Hi {name},\n\nThanks for the idea! I've logged it with the product team and added your vote.",
        "resolved",
    ),
]

ARTICLES = [
    (
        "Export your notes as Markdown, PDF or HTML",
        "sync",
        "Go to Settings, then Data, then Export.\n\nChoose Markdown for plain files you can open anywhere, PDF for printing, or HTML for a browsable copy. You'll get a zip file by e-mail when it's ready; large accounts take a few minutes.\n\nFolders and tags are kept, and attachments are included.",
        "download backup zip markdown export",
    ),
    (
        "Fix notes that aren't syncing",
        "sync",
        "1. Check you're signed in to the same account on every device.\n2. Pull down on the notes list to sync now.\n3. If a device stays behind, sign out and in again on that device.\n\nStill stuck? Open a ticket and attach the sync log from Settings, Help, Send logs.",
        "sync syncing phone laptop devices missing update",
    ),
    (
        "Find a note you lost",
        "sync",
        "Deleted notes stay in Trash for 30 days. Notes changed in two places at once are kept as conflict copies in Trash, Conflicts.\n\nYou can restore either with one click.",
        "lost missing deleted restore trash conflict offline",
    ),
    (
        "Change your plan or billing cycle",
        "billing",
        "Settings, Plan lets you switch between monthly and yearly or change plan. When you switch, the unused part of the current period is credited, so you never pay twice.",
        "yearly monthly upgrade downgrade plan switch",
    ),
    (
        "Get a refund",
        "billing",
        "If you were charged by mistake, open a ticket in the Billing topic and we'll refund within one working day. Refunds take up to 5 working days to show, depending on your bank.",
        "refund charged twice money back charge",
    ),
    (
        "Add company details to invoices",
        "billing",
        "Settings, Billing, Invoice details: add your company name, address and VAT number. New invoices include them, and you can regenerate past invoices from the same page.",
        "invoice vat address company receipt",
    ),
    (
        "Reset your password",
        "account",
        "Use Forgot password on the sign-in page. The e-mail comes from no-reply@lumen-notes.example; if it doesn't arrive within 5 minutes, check spam, or ask your IT team whether they filter it.",
        "password reset email forgot sign in login",
    ),
    (
        "Set up two-factor sign-in",
        "account",
        "Settings, Security, Two-factor. Scan the code with any authenticator app. If codes are rejected, make sure your phone's clock is set automatically.",
        "2fa two factor authenticator codes security",
    ),
    (
        "Manage your team's members and admins",
        "account",
        "Team, Members lets admins invite people, remove them and make others admins. Removed members' notes move to the admin who removed them.",
        "team admin members invite remove",
    ),
    (
        "Stay signed in on Android",
        "mobile",
        "Some phones clear app data to save battery. Exclude Lumen Notes from battery optimisation in your phone's settings, under Apps, Lumen Notes, Battery.",
        "android signed out battery login every day",
    ),
    (
        "Use home screen widgets",
        "mobile",
        "Long-press your home screen, add the Lumen Notes widget and pick a notebook. Widgets refresh after each sync and when you open the app.",
        "widget iphone home screen ios",
    ),
]


def _user(username: str, first: str, last: str, *, domain: str) -> User:
    user = User.objects.create_user(username, email=f"{username}@{domain}", first_name=first, last_name=last)
    user.set_unusable_password()  # demo people sign in through the demo buttons only
    user.save()
    return user


@transaction.atomic
def seed(now=None) -> None:
    """Deletes every ticket and demo person, then loads the demo data around `now`."""
    rnd = random.Random(7)
    now = now or timezone.now()
    Event.objects.all().delete()
    Comment.objects.all().delete()
    Ticket.objects.all().delete()
    Article.objects.all().delete()
    Macro.objects.all().delete()
    Category.objects.all().delete()
    names = [a[0] for a in AGENTS] + [c[0] for c in CUSTOMERS]
    User.objects.filter(username__in=names).delete()

    group, _ = Group.objects.get_or_create(name=AGENT_GROUP)
    agents = {u: _user(u, f, last, domain="lumen-notes.example") for u, f, last in AGENTS}
    for a in agents.values():
        a.groups.add(group)
    companies = ["northwind.example", "acme.example", "brightside.example", "copperleaf.example", "fjord.example"]
    customers = {u: _user(u, f, last, domain=companies[i % len(companies)]) for i, (u, f, last) in enumerate(CUSTOMERS)}

    cats = {slug: Category.objects.create(name=n, slug=slug, colour=c) for n, slug, c in CATEGORIES}
    for title, cat, body, keys in ARTICLES:
        Article.objects.create(
            title=title,
            slug=slugify(title)[:150],
            category=cats[cat],
            body=body,
            keywords=keys,
            views=rnd.randint(40, 900),
            helpful=rnd.randint(5, 120),
        )
    for title, body, status in MACROS:
        Macro.objects.create(title=title, body=body, set_status=status)

    comments: list[Comment] = []
    events: list[Event] = []
    agent_list = list(agents.values())
    weights = [4, 4, 3, 2]  # Sam and Priya take a little more

    def name(u):
        return u.get_full_name()

    def make(requester, cat_slug, problem, created, priority, *, channel=None, story="auto", assignee=None):
        subject, text, answer = problem
        t = Ticket(
            title=subject,
            description=text,
            priority=priority,
            category=cats[cat_slug],
            requester=requester,
            channel=channel or rnd.choices(["web", "email", "api"], [60, 35, 5])[0],
            created_at=created,
        )
        t.set_service_level()
        t.assignee = assignee or rnd.choices(agent_list, weights)[0]
        t.save()
        events.append(
            Event(
                ticket=t,
                actor=requester,
                kind="opened",
                message=f"{name(requester)} opened the ticket",
                created_at=created,
            )
        )
        events.append(
            Event(
                ticket=t,
                kind="assigned",
                message=f"Assigned to {name(t.assignee)}, who had the fewest open tickets",
                created_at=created + timedelta(seconds=5),
            )
        )
        first_h, fix_h = Ticket.SLA_HOURS[priority]
        if story == "new":
            # Not answered yet; its deadline may already have passed.
            t.save()
            return t
        # First reply: usually well inside the target, sometimes late.
        late = rnd.random() < 0.12
        delay = timedelta(hours=first_h * (rnd.uniform(1.1, 2.5) if late else rnd.uniform(0.08, 0.85)))
        replied = created + delay
        if replied >= now:
            t.save()
            return t
        t.first_response_at = replied
        t.status = Ticket.Status.IN_PROGRESS
        comments.append(
            Comment(
                ticket=t,
                author=t.assignee,
                body=answer if story in ("solve", "auto") else "Thanks, looking into this now.",
                created_at=replied,
            )
        )
        if rnd.random() < 0.25:
            comments.append(
                Comment(
                    ticket=t,
                    author=t.assignee,
                    body=rnd.choice(
                        [
                            "Reproduced on staging.",
                            "Same as last week's report; linking them.",
                            "Asked engineering on the bug channel.",
                        ]
                    ),
                    internal=True,
                    created_at=replied + timedelta(minutes=3),
                )
            )
        if story == "waiting":
            t.status, t.paused_since = Ticket.Status.WAITING, replied
            events.append(
                Event(
                    ticket=t,
                    actor=t.assignee,
                    kind="status",
                    message=f"{name(t.assignee)} set the status to waiting on requester",
                    created_at=replied,
                )
            )
            t.save()
            return t
        if story == "progress":
            t.save()
            return t
        solved = created + timedelta(
            hours=fix_h * (rnd.uniform(1.05, 1.6) if rnd.random() < 0.1 else rnd.uniform(0.1, 0.9))
        )
        solved = max(solved, replied + timedelta(minutes=10))
        if solved >= now:
            t.save()
            return t
        if rnd.random() < 0.35:
            comments.append(
                Comment(
                    ticket=t,
                    author=requester,
                    body=rnd.choice(
                        [
                            "That worked, thank you!",
                            "Perfect, thanks for the quick help.",
                            "Great, all sorted.",
                            "Thanks. It works now.",
                        ]
                    ),
                    created_at=solved - timedelta(minutes=20),
                )
            )
        t.status, t.resolved_at = Ticket.Status.RESOLVED, solved
        events.append(
            Event(
                ticket=t,
                actor=t.assignee,
                kind="status",
                message=f"{name(t.assignee)} set the status to resolved",
                created_at=solved,
            )
        )
        if solved < now - timedelta(days=4):
            t.status = Ticket.Status.CLOSED
        if rnd.random() < 0.6:
            r = rnd.choices([5, 4, 3, 2, 1], [58, 24, 9, 5, 4])[0]
            t.rating, t.rated_at = r, solved + timedelta(hours=rnd.uniform(1, 30))
            if t.rated_at > now:
                t.rated_at = now
            if rnd.random() < 0.3:
                t.rating_comment = rnd.choice(
                    {
                        5: [
                            "Fast and friendly, thank you!",
                            f"{t.assignee.first_name} sorted it in minutes.",
                            "Clear steps, worked first time.",
                        ],
                        4: ["Good help, took a day though.", "Solved, thanks."],
                        3: ["Fixed in the end but I had to explain twice."],
                        2: ["Took too long to get a real answer."],
                        1: ["Still not happy with the double charge."],
                    }[r]
                )
        t.save()
        return t

    def problem(cat=None):
        cat = cat or rnd.choices(list(PROBLEMS), [24, 30, 22, 16, 8])[0]
        return cat, rnd.choice(PROBLEMS[cat])

    def prio():
        return rnd.choices([1, 2, 3, 4], [15, 55, 22, 8])[0]

    others = [c for u, c in customers.items() if u != "maria"]
    # Six weeks of history: more on weekdays, during working hours.
    for days_ago in range(42, 0, -1):
        day = (now - timedelta(days=days_ago)).replace(hour=0, minute=0, second=0, microsecond=0)
        count = rnd.randint(5, 9) if day.weekday() < 5 else rnd.randint(1, 3)
        for _ in range(count):
            created = day + timedelta(hours=rnd.uniform(7, 19))
            cat, p = problem()
            story = "solve" if days_ago > 3 else rnd.choice(["solve", "solve", "progress", "waiting"])
            make(rnd.choice(others), cat, p, created, prio(), story=story)

    # Today's queue, built so that some deadlines have passed and some are close.
    for hours_ago, pr, story, unassigned in [
        (9, 3, "new", False),
        (6, 4, "new", False),
        (3.5, 3, "new", False),
        (2.2, 4, "new", True),
        (7.6, 2, "new", False),
        (0.8, 3, "new", True),
        (0.4, 2, "new", True),
        (5, 2, "progress", False),
        (26, 2, "progress", False),
        (30, 3, "progress", False),
        (2, 1, "new", False),
        (20, 1, "new", False),
        (12, 2, "waiting", False),
    ]:
        cat, p = problem()
        t = make(
            rnd.choice(others),
            cat,
            p,
            now - timedelta(hours=hours_ago),
            pr,
            story=story,
            assignee=agents["sam"] if rnd.random() < 0.5 else None,
        )
        if unassigned and t.first_response_at is None:
            Ticket.objects.filter(pk=t.pk).update(assignee=None)
            events[:] = [e for e in events if not (e.ticket_id == t.pk and e.kind == "assigned")]

    # Maria's own tickets, the same whenever the demo starts.
    maria, sam, priya = customers["maria"], agents["sam"], agents["priya"]
    t1 = make(
        maria, "sync", PROBLEMS["sync"][0], now - timedelta(hours=5), 3, story="progress", assignee=sam, channel="web"
    )
    Comment.objects.filter(ticket=t1).delete()
    comments[:] = [c for c in comments if c.ticket_id != t1.pk]
    comments += [
        Comment(
            ticket=t1,
            author=sam,
            body="Hi Maria, thanks for the details. Could you send the sync log from the phone? Settings, Help, Send logs.",
            created_at=t1.created_at + timedelta(minutes=50),
        ),
        Comment(
            ticket=t1,
            author=maria,
            body="Sent just now. The laptop is on 8.4.1 and the phone on 8.3.0.",
            created_at=t1.created_at + timedelta(hours=1, minutes=20),
        ),
        Comment(
            ticket=t1,
            author=sam,
            body="Phone is two versions behind and its sync token expired; asked engineering whether 8.3 can refresh it on its own.",
            internal=True,
            created_at=t1.created_at + timedelta(hours=1, minutes=35),
        ),
    ]
    Ticket.objects.filter(pk=t1.pk).update(first_response_at=t1.created_at + timedelta(minutes=50))
    make(
        maria,
        "billing",
        ("Invoice shows the wrong VAT number", "Our December invoice has last year's VAT number on it.", ""),
        now - timedelta(hours=28),
        2,
        story="waiting",
        assignee=priya,
    )
    t3 = make(maria, "sync", PROBLEMS["sync"][3], now - timedelta(days=2, hours=3), 2, story="solve", assignee=priya)
    Ticket.objects.filter(pk=t3.pk).update(
        status=Ticket.Status.RESOLVED,
        resolved_at=t3.created_at + timedelta(hours=4),
        rating=None,
        rated_at=None,
        rating_comment="",
    )
    t4 = make(maria, "billing", PROBLEMS["billing"][1], now - timedelta(days=12), 2, story="solve", assignee=sam)
    Ticket.objects.filter(pk=t4.pk).update(
        status=Ticket.Status.CLOSED,
        resolved_at=t4.created_at + timedelta(hours=6),
        rating=5,
        rating_comment="Quick and clear, thank you Sam!",
        rated_at=t4.created_at + timedelta(hours=9),
    )

    Comment.objects.bulk_create(comments)
    Event.objects.bulk_create(events)
