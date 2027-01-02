"""Ticket changes, kept out of views so the HTML pages and the API behave the same."""

from django.contrib.auth.models import AbstractBaseUser, User
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Max, Q
from django.utils import timezone

from .models import Category, Comment, Event, Macro, Ticket
from .notify import queue
from .permissions import AGENT_GROUP, is_agent


def _name(user: AbstractBaseUser | None) -> str:
    if user is None:
        return "nobody"
    return user.get_full_name() or user.get_username()


def _log(ticket: Ticket, actor: AbstractBaseUser | None, kind: str, message: str, now=None) -> None:
    Event.objects.create(ticket=ticket, actor=actor, kind=kind, message=message, created_at=now or timezone.now())


def least_busy_agent(category: Category | None = None) -> User | None:
    """The agent with the fewest active tickets; ties go to whoever has gone longest without a new one."""
    agents = User.objects.filter(groups__name=AGENT_GROUP, is_active=True).annotate(
        load=Count("assigned_tickets", filter=Q(assigned_tickets__status__in=Ticket.ACTIVE)),
        newest=Max("assigned_tickets__created_at"),
    )
    return agents.order_by("load", F("newest").asc(nulls_first=True), "pk").first()


@transaction.atomic
def open_ticket(
    requester: AbstractBaseUser,
    *,
    title: str,
    description: str,
    priority: int,
    category: Category | None = None,
    channel: str = Ticket.Channel.WEB,
    auto_assign: bool = True,
    key: str | None = None,
) -> Ticket:
    """With a `key`, sending the same ticket twice (a double click, a retry) opens it once."""
    if key and (before := Ticket.objects.filter(requester=requester, key=key).first()):
        return before
    # Requesters can't mark their own ticket urgent; agents can raise it after triage.
    if priority == Ticket.Priority.URGENT and not is_agent(requester):
        priority = Ticket.Priority.HIGH
    ticket = Ticket(
        requester=requester,
        title=title,
        description=description,
        priority=priority,
        category=category,
        channel=channel,
        key=key,
    )
    ticket.set_service_level()
    try:
        with transaction.atomic():
            ticket.save()
    except IntegrityError:
        if not key:
            raise
        return Ticket.objects.get(requester=requester, key=key)  # its twin got there first
    _log(ticket, requester, "opened", f"{_name(requester)} opened the ticket")
    if auto_assign and (agent := least_busy_agent(category)) is not None:
        ticket.assignee = agent
        ticket.save(update_fields=["assignee"])
        _log(ticket, None, "assigned", f"Assigned to {_name(agent)}, who had the fewest open tickets")
        queue(ticket, agent, requester, f"A new ticket from {_name(requester)} is yours.", description)
    queue(ticket, requester, None, "Thanks, we have your message and will reply here.", "")
    return ticket


@transaction.atomic
def add_comment(
    user: AbstractBaseUser,
    ticket: Ticket,
    *,
    body: str,
    internal: bool = False,
    set_status: str | None = None,
    key: str | None = None,
) -> Comment:
    ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
    # Agents can ask for help too: on their own ticket they are the requester, not the answer.
    agent = is_agent(user) and ticket.requester_id != user.pk
    if not agent and ticket.requester_id != user.pk:
        raise PermissionDenied
    if internal and not agent:
        raise PermissionDenied("Only agents can add internal notes.")
    if ticket.status == Ticket.Status.CLOSED:
        raise ValidationError("This ticket is closed. Please open a new one.")
    # The ticket is locked, so a second click waits here and then finds the first one's reply.
    if key and (before := Comment.objects.filter(author=user, key=key).first()):
        return before
    now = timezone.now()
    comment = Comment.objects.create(ticket=ticket, author=user, body=body, internal=internal, created_at=now, key=key)
    fields = ["updated_at"]
    if agent and not internal and ticket.first_response_at is None:
        ticket.first_response_at = now
        fields.append("first_response_at")
    # A reply from the requester brings a waiting or resolved ticket back to the agents.
    if not agent and ticket.status in (Ticket.Status.WAITING, Ticket.Status.RESOLVED):
        ticket.move_to(Ticket.Status.OPEN, now)
        fields += ["status", "resolved_at", "paused_since", "paused_total", "resolution_due", "first_response_due"]
        _log(ticket, user, "reopened", f"{_name(user)} replied, so the ticket is open again", now)
    elif agent and set_status and set_status != ticket.status:
        ticket.move_to(set_status, now)
        fields += ["status", "resolved_at", "paused_since", "paused_total", "resolution_due", "first_response_due"]
        _log(ticket, user, "status", f"{_name(user)} set the status to {ticket.get_status_display().lower()}", now)
    if agent and not internal and ticket.status == Ticket.Status.OPEN and set_status is None:
        # Answering an open ticket means someone is on it.
        ticket.move_to(Ticket.Status.IN_PROGRESS, now)
        fields += ["status", "resolved_at"]
    if agent and ticket.assignee_id is None:
        ticket.assignee = user
        fields.append("assignee")
        _log(ticket, user, "assigned", f"{_name(user)} took the ticket", now)
    ticket.save(update_fields=list(dict.fromkeys(fields)))
    if internal:
        queue(ticket, ticket.assignee, user, f"{_name(user)} added an internal note.", body)
    elif agent:
        queue(ticket, ticket.requester, user, f"{_name(user)} replied to your ticket.", body)
    else:
        queue(ticket, ticket.assignee, user, f"{_name(user)} wrote back.", body)
    return comment


@transaction.atomic
def update_ticket(
    user: AbstractBaseUser,
    ticket: Ticket,
    *,
    status: str | None = None,
    priority: int | None = None,
    assignee: AbstractBaseUser | None = None,
    unassign: bool = False,
    category: Category | None = None,
    clear_category: bool = False,
    expected: dict | None = None,
) -> Ticket:
    """`expected` is what the caller saw in the fields they are changing. If someone else has changed
    one of those since, nothing is saved, rather than quietly undoing the other person's work."""
    if not is_agent(user):
        raise PermissionDenied("Only agents can change a ticket.")
    ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
    if assignee is not None and not (assignee.is_active and is_agent(assignee)):
        raise ValidationError("Tickets can only be assigned to agents.")
    for field, seen in (expected or {}).items():
        if getattr(ticket, field) != seen:
            now_is = getattr(ticket, f"get_{field}_display", lambda f=field: str(getattr(ticket, f) or "nothing"))()
            raise ValidationError(f"Someone else just changed the {field} to {now_is}. Check it, then save again.")
    now = timezone.now()
    who = _name(user)
    if unassign and ticket.assignee_id is not None:
        ticket.assignee = None
        _log(ticket, user, "assigned", f"{who} unassigned the ticket", now)
    elif assignee is not None and assignee.pk != ticket.assignee_id:
        ticket.assignee = assignee
        _log(ticket, user, "assigned", f"{who} assigned it to {_name(assignee)}", now)
        queue(ticket, assignee, user, f"{who} assigned a ticket to you.", ticket.description)
    if priority is not None and priority != ticket.priority:
        old = ticket.get_priority_display().lower()
        ticket.priority = priority
        # A new priority means new targets, still counted from when the ticket was opened.
        ticket.set_service_level()
        _log(
            ticket,
            user,
            "priority",
            f"{who} changed the priority from {old} to {ticket.get_priority_display().lower()}",
            now,
        )
    if clear_category and ticket.category_id is not None:
        ticket.category = None
        _log(ticket, user, "category", f"{who} cleared the category", now)
    elif category is not None and category.pk != ticket.category_id:
        ticket.category = category
        _log(ticket, user, "category", f"{who} moved it to {category.name}", now)
    if status is not None and status != ticket.status:
        ticket.move_to(status, now)
        _log(ticket, user, "status", f"{who} set the status to {ticket.get_status_display().lower()}", now)
        if status == Ticket.Status.IN_PROGRESS and ticket.assignee is None:
            ticket.assignee = user  # whoever picks it up owns it
            _log(ticket, user, "assigned", f"{who} took the ticket", now)
    ticket.save()
    return ticket


def apply_macro(user: AbstractBaseUser, ticket: Ticket, macro: Macro) -> Comment:
    """Sends a saved reply, with the requester's first name filled in, and moves the ticket on."""
    if not is_agent(user):
        raise PermissionDenied("Only agents can use saved replies.")
    first = ticket.requester.first_name or ticket.requester.get_username()
    return add_comment(user, ticket, body=macro.body.replace("{name}", first), set_status=macro.set_status or None)


@transaction.atomic
def rate_ticket(user: AbstractBaseUser, ticket: Ticket, *, rating: int, comment: str = "") -> Ticket:
    ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
    if ticket.requester_id != user.pk:
        raise PermissionDenied("Only the person who asked can rate the answer.")
    if ticket.status not in (Ticket.Status.RESOLVED, Ticket.Status.CLOSED):
        raise ValidationError("You can rate a ticket once it's resolved.")
    if ticket.rating is not None:
        raise ValidationError("You've already rated this ticket. Thank you!")
    if not 1 <= rating <= 5:
        raise ValidationError("Pick between 1 and 5 stars.")
    ticket.rating, ticket.rating_comment, ticket.rated_at = rating, comment.strip()[:500], timezone.now()
    ticket.save(update_fields=["rating", "rating_comment", "rated_at", "updated_at"])
    _log(ticket, user, "rated", f"{_name(user)} rated the answer {rating} out of 5")
    return ticket


__all__ = [
    "AGENT_GROUP",
    "add_comment",
    "apply_macro",
    "least_busy_agent",
    "open_ticket",
    "rate_ticket",
    "update_ticket",
]
