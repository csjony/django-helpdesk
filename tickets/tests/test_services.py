import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from tickets import services
from tickets.models import Ticket

pytestmark = pytest.mark.django_db


def new_ticket(user, **kw):
    return services.open_ticket(
        user, title=kw.get("title", "Printer jam"), description="Paper stuck", priority=kw.get("priority", 2)
    )


def test_requesters_cannot_mark_their_own_ticket_urgent(alice, agent):
    assert new_ticket(alice, priority=Ticket.Priority.URGENT).priority == Ticket.Priority.HIGH
    assert new_ticket(agent, priority=Ticket.Priority.URGENT).priority == Ticket.Priority.URGENT


def test_only_agents_change_tickets(alice, agent):
    t = new_ticket(alice)
    with pytest.raises(PermissionDenied):
        services.update_ticket(alice, t, status=Ticket.Status.RESOLVED)
    t = services.update_ticket(agent, t, status=Ticket.Status.IN_PROGRESS)
    assert t.status == Ticket.Status.IN_PROGRESS
    assert t.assignee == agent  # picking it up assigns it


def test_status_transitions_are_enforced(alice, agent):
    t = new_ticket(alice)
    t = services.update_ticket(agent, t, status=Ticket.Status.RESOLVED)
    assert t.resolved_at is not None
    t = services.update_ticket(agent, t, status=Ticket.Status.CLOSED)
    with pytest.raises(ValidationError, match="can't go from closed to open"):
        services.update_ticket(agent, t, status=Ticket.Status.OPEN)


def test_requester_reply_reopens_a_resolved_ticket(alice, agent):
    t = services.update_ticket(agent, new_ticket(alice), status=Ticket.Status.RESOLVED)
    services.add_comment(alice, t, body="Still broken")
    t.refresh_from_db()
    assert t.status == Ticket.Status.OPEN
    assert t.resolved_at is None


def test_internal_notes_are_agents_only(alice, agent):
    t = new_ticket(alice)
    with pytest.raises(PermissionDenied):
        services.add_comment(alice, t, body="sneaky", internal=True)
    services.add_comment(agent, t, body="Check the toner first", internal=True)


def test_nobody_else_can_comment_and_closed_tickets_take_no_replies(alice, bob, agent):
    t = new_ticket(alice)
    with pytest.raises(PermissionDenied):
        services.add_comment(bob, t, body="hi")
    services.update_ticket(agent, t, status=Ticket.Status.CLOSED)
    with pytest.raises(ValidationError, match="closed"):
        services.add_comment(alice, t, body="one more thing")


def test_tickets_can_only_be_assigned_to_agents(alice, bob, agent):
    with pytest.raises(ValidationError):
        services.update_ticket(agent, new_ticket(alice), assignee=bob)
