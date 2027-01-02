import pytest
from django.test import Client
from django.urls import reverse

from tickets import services
from tickets.models import Comment, Ticket

pytestmark = pytest.mark.django_db


def login(user, password, csrf=False):
    client = Client(enforce_csrf_checks=csrf)
    assert client.login(username=user.username, password=password)
    return client


def test_pages_need_sign_in(client):
    response = client.get(reverse("ticket-list"))
    assert response.status_code == 302
    assert response.url.startswith(reverse("login"))


def test_requester_creates_and_sees_only_their_tickets(alice, bob):
    c = login(alice, "pw-alice-123")
    response = c.post(reverse("ticket-create"), {"title": "VPN down", "description": "Can't connect", "priority": 2})
    ticket = Ticket.objects.get()
    assert response.status_code == 302 and response.url == ticket.get_absolute_url()

    other = services.open_ticket(bob, title="Bob's laptop", description="x", priority=2)
    page = c.get(reverse("ticket-list")).content.decode()
    assert "VPN down" in page and "Bob&#x27;s laptop" not in page and "Bob's laptop" not in page
    # Someone else's ticket is a 404, so ticket numbers don't reveal anything.
    assert c.get(reverse("ticket-detail", args=[other.pk])).status_code == 404


def test_internal_notes_are_hidden_from_the_requester(alice, agent):
    t = services.open_ticket(alice, title="Email", description="x", priority=2)
    services.add_comment(agent, t, body="Known outage, ETA 2h", internal=True)
    services.add_comment(agent, t, body="We're on it", internal=False)

    page = login(alice, "pw-alice-123").get(t.get_absolute_url()).content.decode()
    assert "We're on it" in page or "We&#x27;re on it" in page
    assert "Known outage" not in page

    agent_page = login(agent, "pw-agent-123").get(t.get_absolute_url()).content.decode()
    assert "Known outage" in agent_page


def test_forms_reject_posts_without_a_csrf_token(alice):
    c = login(alice, "pw-alice-123", csrf=True)
    response = c.post(reverse("ticket-create"), {"title": "x", "description": "y", "priority": 2})
    assert response.status_code == 403
    assert not Ticket.objects.exists()


def test_forms_accept_posts_with_the_csrf_token(alice):
    c = login(alice, "pw-alice-123", csrf=True)
    c.get(reverse("ticket-create"))
    token = c.cookies["csrftoken"].value
    response = c.post(
        reverse("ticket-create"), {"title": "x", "description": "y", "priority": 2, "csrfmiddlewaretoken": token}
    )
    assert response.status_code == 302
    assert Ticket.objects.count() == 1


def fields(client, ticket) -> dict:
    """What the ticket's form on the page would send, as a browser does."""
    form = client.get(reverse("ticket-detail", args=[ticket.pk])).context["update_form"]
    data = {f.html_name: f.value() for f in form} | {f.html_initial_name: f.value() for f in form}
    return {k: "" if v is None else getattr(v, "pk", v) for k, v in data.items()}


def test_agent_updates_ticket_through_the_form(alice, agent):
    t = services.open_ticket(alice, title="Monitor", description="flickers", priority=2)
    c = login(agent, "pw-agent-123")
    form = fields(c, t)
    assert form["initial-status"] == form["status"] == "open"
    c.post(reverse("ticket-update", args=[t.pk]), {**form, "status": "in_progress", "priority": 3})
    t.refresh_from_db()
    assert (t.status, t.priority, t.assignee) == ("in_progress", 3, agent)


def test_requester_cannot_use_the_update_form(alice):
    t = services.open_ticket(alice, title="Monitor", description="x", priority=2)
    c = login(alice, "pw-alice-123")
    response = c.post(reverse("ticket-update", args=[t.pk]), {"status": "closed", "priority": 2})
    assert response.status_code == 403
    t.refresh_from_db()
    assert t.status == "open"


def test_comment_form(alice):
    t = services.open_ticket(alice, title="Wifi", description="slow", priority=2)
    login(alice, "pw-alice-123").post(reverse("ticket-comment", args=[t.pk]), {"body": "Still slow"})
    assert Comment.objects.get().body == "Still slow"
