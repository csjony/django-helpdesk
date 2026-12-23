from datetime import timedelta

import pytest
from django.contrib.auth.models import Group, User
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from tickets import help, services
from tickets.models import Article, Category, Event, Macro, Ticket
from tickets.permissions import AGENT_GROUP

pytestmark = pytest.mark.django_db


def _agent(name: str, password: str = "pw-agent-123") -> User:
    user = User.objects.create_user(name, password=password, first_name=name.title())
    user.groups.add(Group.objects.get_or_create(name=AGENT_GROUP)[0])
    return user


def test_service_level_comes_from_priority(alice, agent):
    t = services.open_ticket(alice, title="Down", description="x", priority=Ticket.Priority.HIGH)
    assert t.first_response_due - t.created_at == timedelta(hours=4)
    assert t.resolution_due - t.created_at == timedelta(hours=24)
    assert t.sla_state()["kind"] == "reply"
    # Raising the priority tightens the deadline, still counted from when it was opened.
    services.update_ticket(agent, t, priority=Ticket.Priority.URGENT)
    t.refresh_from_db()
    assert t.first_response_due - t.created_at == timedelta(hours=1)
    assert "changed the priority from high to urgent" in t.events.last().message


def test_only_a_public_agent_reply_counts_as_the_first_response(alice, agent):
    t = services.open_ticket(alice, title="Help", description="x", priority=2)
    services.add_comment(agent, t, body="Looking", internal=True)
    t.refresh_from_db()
    assert t.first_response_at is None
    services.add_comment(alice, t, body="Any news?")
    t.refresh_from_db()
    assert t.first_response_at is None
    services.add_comment(agent, t, body="On it")
    t.refresh_from_db()
    assert t.first_response_at is not None and t.status == "in_progress" and t.first_response_met()
    assert t.sla_state()["kind"] == "resolve"


def test_waiting_on_the_requester_stops_the_clock(alice, agent):
    t = services.open_ticket(alice, title="Invoice", description="x", priority=2)
    services.add_comment(agent, t, body="Which invoice?", set_status="waiting")
    t.refresh_from_db()
    due = t.resolution_due
    assert t.status == "waiting" and t.sla_state() is None
    # Pretend the customer took two days to answer.
    Ticket.objects.filter(pk=t.pk).update(paused_since=t.paused_since - timedelta(days=2))
    services.add_comment(alice, t, body="The December one")
    t.refresh_from_db()
    assert t.status == "open"
    assert t.resolution_due - due >= timedelta(days=2)


def test_new_tickets_go_to_the_least_busy_agent(alice):
    busy, free = _agent("busy"), _agent("free")
    for i in range(2):
        Ticket.objects.create(title=f"t{i}", description="x", requester=alice, assignee=busy)
    t = services.open_ticket(alice, title="New", description="x", priority=2)
    assert t.assignee == free
    assert Event.objects.filter(ticket=t, kind="assigned").exists()


def test_saved_reply_fills_the_name_and_moves_the_ticket(alice, agent):
    alice.first_name = "Alice"
    alice.save()
    t = services.open_ticket(alice, title="Bug", description="x", priority=2)
    macro = Macro.objects.create(title="Fixed", body="Hi {name}, fixed in 8.4.", set_status="resolved")
    c = services.apply_macro(agent, t, macro)
    t.refresh_from_db()
    assert c.body == "Hi Alice, fixed in 8.4." and t.status == "resolved"
    with pytest.raises(PermissionDenied):
        services.apply_macro(alice, t, macro)


def test_ratings(alice, bob, agent):
    t = services.open_ticket(alice, title="Bug", description="x", priority=2)
    with pytest.raises(ValidationError):
        services.rate_ticket(alice, t, rating=5)  # not resolved yet
    services.update_ticket(agent, t, status="resolved")
    with pytest.raises(PermissionDenied):
        services.rate_ticket(bob, t, rating=1)
    services.rate_ticket(alice, t, rating=4, comment="Thanks")
    with pytest.raises(ValidationError):
        services.rate_ticket(alice, t, rating=5)
    t.refresh_from_db()
    assert (t.rating, t.rating_comment) == (4, "Thanks")


def test_help_suggestions_match_what_people_write():
    cat = Category.objects.create(name="Sync", slug="sync")
    Article.objects.create(
        title="Fix notes that aren't syncing",
        slug="fix-sync",
        category=cat,
        body="Pull down to sync.",
        keywords="phone laptop",
    )
    Article.objects.create(title="Get a refund", slug="refund", category=cat, body="Billing team refunds.")
    assert [a.slug for a in help.suggest("My notes are not syncing to my phone")] == ["fix-sync"]
    assert help.suggest("the and of") == []


def _client(user, password) -> Client:
    c = Client()
    assert c.login(username=user.username, password=password)
    return c


def test_agent_pages_and_queues(alice, agent):
    old = services.open_ticket(
        alice, title="Old urgent", description="x", priority=Ticket.Priority.URGENT, auto_assign=False
    )
    Ticket.objects.filter(pk=old.pk).update(first_response_due=timezone.now() - timedelta(minutes=30))
    c = _client(agent, "pw-agent-123")
    assert "Past their deadline" in c.get(reverse("home")).content.decode()
    attention = c.get(reverse("ticket-list") + "?view=attention").content.decode()
    assert "Old urgent" in attention and "Reply overdue 30m" in attention
    assert "Old urgent" in c.get(reverse("ticket-list") + "?view=unassigned").content.decode()
    assert c.get(reverse("reports")).status_code == 200
    detail = c.get(reverse("ticket-detail", args=[old.pk])).content.decode()
    assert "Service level" in detail


def test_customers_dont_see_agent_pages_or_internal_history(alice, agent):
    t = services.open_ticket(alice, title="Bug", description="x", priority=2)
    services.add_comment(agent, t, body="Secret plan", internal=True)
    c = _client(alice, "pw-alice-123")
    assert c.get(reverse("reports")).status_code == 404
    page = c.get(reverse("ticket-detail", args=[t.pk])).content.decode()
    assert "Secret plan" not in page and "took the ticket" not in page
    assert c.post(reverse("ticket-macro", args=[t.pk, Macro.objects.create(title="m", body="b").pk])).status_code == 404
    c.post(reverse("ticket-rate", args=[t.pk]), {"rating": 5})
    t.refresh_from_db()
    assert t.rating is None  # not resolved yet
