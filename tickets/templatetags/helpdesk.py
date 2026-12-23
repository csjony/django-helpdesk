from django import template
from django.utils import timezone

register = template.Library()


@register.filter
def duration(seconds) -> str:
    """3700 -> '1h 1m', in words people read at a glance."""
    if seconds is None:
        return ""
    s = abs(int(seconds))
    days, rest = divmod(s, 86400)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60
    if days:
        return f"{days}d {hours}h" if hours else f"{days}d"
    if hours:
        return f"{hours}h {minutes}m" if minutes else f"{hours}h"
    return f"{minutes}m"


@register.filter
def hours(value) -> str:
    if value is None:
        return "–"
    return f"{value:.1f}h" if value < 10 else f"{value:.0f}h"


@register.filter
def initials(user) -> str:
    name = (user.get_full_name() if user else "") or (user.get_username() if user else "?")
    return "".join(p[0] for p in name.split()[:2]).upper()


@register.filter
def name(user) -> str:
    if not user:
        return "Nobody"
    return user.get_full_name() or user.get_username()


@register.filter
def ago(value) -> str:
    if not value:
        return ""
    s = int((timezone.now() - value).total_seconds())
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{s // 60} min ago"
    if s < 86400:
        return f"{s // 3600} h ago"
    days = s // 86400
    return "yesterday" if days == 1 else f"{days} days ago"


@register.filter
def avg(values) -> str:
    values = list(values)
    return f"{sum(values) / len(values):.1f}" if values else "–"


@register.simple_tag
def sla_badge(ticket):
    """The deadline that matters, as a coloured badge: reply due in 35m, overdue 2h, and so on."""
    s = ticket.sla
    if s is None:
        if ticket.status == "waiting":
            return template.defaultfilters.mark_safe(
                '<span class="sla paused" title="The clock stops while we wait for the requester">Clock paused</span>'
            )
        return ""
    what = "Reply" if s["kind"] == "reply" else "Fix"
    if s["state"] == "breached":
        text = f"{what} overdue {duration(s['seconds'])}"
    else:
        text = f"{what} due in {duration(s['seconds'])}"
    return template.defaultfilters.mark_safe(f'<span class="sla {s["state"]}">{text}</span>')
