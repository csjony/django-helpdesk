"""Ticket changes, kept out of views so the HTML pages and the API behave the same."""

from django.contrib.auth.models import AbstractBaseUser
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from .models import Comment, Ticket
from .permissions import AGENT_GROUP, is_agent


def open_ticket(requester: AbstractBaseUser, *, title: str, description: str, priority: int) -> Ticket:
    # Requesters can't mark their own ticket urgent; agents can raise it after triage.
    if priority == Ticket.Priority.URGENT and not is_agent(requester):
        priority = Ticket.Priority.HIGH
    return Ticket.objects.create(requester=requester, title=title, description=description, priority=priority)


@transaction.atomic
def add_comment(user: AbstractBaseUser, ticket: Ticket, *, body: str, internal: bool = False) -> Comment:
    ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
    agent = is_agent(user)
    if not agent and ticket.requester_id != user.pk:
        raise PermissionDenied
    if internal and not agent:
        raise PermissionDenied("Only agents can add internal notes.")
    if ticket.status == Ticket.Status.CLOSED:
        raise ValidationError("This ticket is closed. Please open a new one.")

    comment = Comment.objects.create(ticket=ticket, author=user, body=body, internal=internal)

    # A reply from the requester brings a waiting or resolved ticket back to the agents.
    if not agent and ticket.status in (Ticket.Status.WAITING, Ticket.Status.RESOLVED):
        ticket.move_to(Ticket.Status.OPEN)
        ticket.save(update_fields=["status", "resolved_at", "updated_at"])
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
) -> Ticket:
    if not is_agent(user):
        raise PermissionDenied("Only agents can change a ticket.")
    ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)

    if assignee is not None and not is_agent(assignee):
        raise ValidationError("Tickets can only be assigned to agents.")
    if unassign:
        ticket.assignee = None
    elif assignee is not None:
        ticket.assignee = assignee
    if priority is not None:
        ticket.priority = priority
    if status is not None:
        ticket.move_to(status)
        if status == Ticket.Status.IN_PROGRESS and ticket.assignee is None:
            ticket.assignee = user  # whoever picks it up owns it
    ticket.save()
    return ticket


__all__ = ["AGENT_GROUP", "add_comment", "open_ticket", "update_ticket"]
