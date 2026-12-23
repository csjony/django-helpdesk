"""Numbers for the agent dashboard and the reports page, computed from tickets and their replies."""

from collections import Counter, defaultdict
from datetime import timedelta
from statistics import median

from django.contrib.auth.models import User
from django.db.models import Count, Q
from django.utils import timezone

from .models import Category, Ticket
from .permissions import AGENT_GROUP


def _hours(delta: timedelta) -> float:
    return round(delta.total_seconds() / 3600, 1)


def queue_counts(user: User) -> dict[str, int]:
    """How many tickets sit in each of the agent's queues, for the sidebar."""
    active = Ticket.objects.filter(status__in=Ticket.ACTIVE)
    now = timezone.now()
    breaching = [
        t for t in active.exclude(status=Ticket.Status.WAITING) if (s := t.sla_state(now)) and s["state"] != "ok"
    ]
    return {
        "mine": active.filter(assignee=user).exclude(status=Ticket.Status.WAITING).count(),
        "unassigned": active.filter(assignee__isnull=True).count(),
        "attention": len(breaching),
        "waiting": active.filter(status=Ticket.Status.WAITING).count(),
        "open": active.count(),
    }


def dashboard(user: User) -> dict:
    now = timezone.now()
    active = list(Ticket.objects.filter(status__in=Ticket.ACTIVE).select_related("requester", "assignee", "category"))
    states = [(t, t.sla_state(now)) for t in active]
    breached = [t for t, s in states if s and s["state"] == "breached"]
    soon = [t for t, s in states if s and s["state"] == "soon"]
    week = now - timedelta(days=7)
    replied = Ticket.objects.filter(first_response_at__gte=week, first_response_at__isnull=False)
    waits = [t.first_response_at - t.created_at for t in replied]
    rated = Ticket.objects.filter(rated_at__gte=now - timedelta(days=30), rating__isnull=False)
    happy = sum(1 for t in rated if t.rating >= 4)

    days = []
    for i in range(13, -1, -1):
        start = (now - timedelta(days=i)).replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)
        days.append(
            {
                "day": start,
                "opened": Ticket.objects.filter(created_at__gte=start, created_at__lt=end).count(),
                "solved": Ticket.objects.filter(resolved_at__gte=start, resolved_at__lt=end).count(),
            }
        )
    peak = max([d["opened"] for d in days] + [d["solved"] for d in days] + [1])
    for d in days:
        d["opened_pct"] = round(d["opened"] / peak * 100)
        d["solved_pct"] = round(d["solved"] / peak * 100)

    by_category = (
        Category.objects.annotate(n=Count("tickets", filter=Q(tickets__status__in=Ticket.ACTIVE)))
        .filter(n__gt=0)
        .order_by("-n")
    )
    attention = sorted(breached + soon, key=lambda t: t.sla_state(now)["due"])
    return {
        "open": len(active),
        "unassigned": sum(1 for t in active if t.assignee_id is None),
        "breached": len(breached),
        "soon": len(soon),
        "mine": sum(1 for t in active if t.assignee_id == user.pk and t.status != Ticket.Status.WAITING),
        "first_reply_median": _hours(median(waits)) if waits else None,
        "csat": round(happy / len(rated) * 100) if rated else None,
        "csat_count": len(rated),
        "days": days,
        "by_category": by_category,
        "attention": attention[:8],
    }


def report(days: int = 30) -> dict:
    now = timezone.now()
    since = now - timedelta(days=days)
    tickets = list(Ticket.objects.filter(created_at__gte=since).select_related("assignee", "category"))
    solved = [t for t in tickets if t.resolved_at]

    # Service levels: share of tickets that got their first reply and their fix in time.
    with_reply = [t for t in tickets if t.first_response_at]
    reply_met = sum(1 for t in with_reply if t.first_response_met())
    fixed_met = sum(1 for t in solved if t.resolution_met())

    by_priority = []
    for p in reversed(Ticket.Priority):
        group = [t for t in with_reply if t.priority == p]
        target = Ticket.SLA_HOURS[p][0]
        waits = [t.first_response_at - t.created_at for t in group]
        by_priority.append(
            {
                "label": p.label,
                "target": target,
                "median": _hours(median(waits)) if waits else None,
                "met": round(sum(1 for t in group if t.first_response_met()) / len(group) * 100) if group else None,
                "count": len(group),
            }
        )

    rated = [t for t in tickets if t.rating]
    stars = Counter(t.rating for t in rated)
    comments = sorted((t for t in rated if t.rating_comment), key=lambda t: t.rated_at, reverse=True)[:5]

    agents = []
    for agent in User.objects.filter(groups__name=AGENT_GROUP).order_by("first_name"):
        mine = [t for t in tickets if t.assignee_id == agent.pk]
        done = [t for t in mine if t.resolved_at]
        waits = [t.first_response_at - t.created_at for t in mine if t.first_response_at]
        scores = [t.rating for t in mine if t.rating]
        agents.append(
            {
                "agent": agent,
                "assigned": len(mine),
                "solved": len(done),
                "first_reply": _hours(median(waits)) if waits else None,
                "csat": round(sum(1 for s in scores if s >= 4) / len(scores) * 100) if scores else None,
                "open": Ticket.objects.filter(assignee=agent, status__in=Ticket.ACTIVE).count(),
            }
        )

    per_category = defaultdict(lambda: {"count": 0, "solved": 0})
    for t in tickets:
        key = t.category.name if t.category else "Uncategorised"
        per_category[key]["count"] += 1
        per_category[key]["solved"] += 1 if t.resolved_at else 0
    top = max([v["count"] for v in per_category.values()] + [1])
    categories = [
        {"name": k, **v, "pct": round(v["count"] / top * 100)}
        for k, v in sorted(per_category.items(), key=lambda kv: -kv[1]["count"])
    ]
    channels = Counter(t.get_channel_display() for t in tickets)

    return {
        "days": days,
        "created": len(tickets),
        "solved": len(solved),
        "resolution_median": _hours(median([t.resolved_at - t.created_at for t in solved])) if solved else None,
        "reply_met": round(reply_met / len(with_reply) * 100) if with_reply else None,
        "fixed_met": round(fixed_met / len(solved) * 100) if solved else None,
        "by_priority": by_priority,
        "csat": round(sum(1 for t in rated if t.rating >= 4) / len(rated) * 100) if rated else None,
        "rated": len(rated),
        "stars": [
            {"stars": s, "count": stars.get(s, 0), "pct": round(stars.get(s, 0) / max(len(rated), 1) * 100)}
            for s in range(5, 0, -1)
        ],
        "comments": comments,
        "agents": agents,
        "categories": categories,
        "channels": channels.most_common(),
    }
