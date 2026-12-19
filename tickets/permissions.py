"""Who may see and do what. Views and the API both go through these functions."""

from django.contrib.auth.models import AbstractBaseUser
from django.db.models import QuerySet

from .models import Comment, Ticket

AGENT_GROUP = "agents"


def is_agent(user: AbstractBaseUser) -> bool:
    return user.is_authenticated and (user.is_staff or user.groups.filter(name=AGENT_GROUP).exists())


def visible_tickets(user: AbstractBaseUser) -> QuerySet[Ticket]:
    """Agents see every ticket; everyone else sees only their own."""
    tickets = Ticket.objects.select_related("requester", "assignee")
    return tickets if is_agent(user) else tickets.filter(requester=user)


def visible_comments(user: AbstractBaseUser, ticket: Ticket) -> QuerySet[Comment]:
    comments = ticket.comments.select_related("author")
    return comments if is_agent(user) else comments.filter(internal=False)
