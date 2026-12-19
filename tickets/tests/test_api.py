import pytest
from rest_framework.test import APIClient

from tickets import services
from tickets.models import Ticket

pytestmark = pytest.mark.django_db


def api(user, csrf=False):
    client = APIClient(enforce_csrf_checks=csrf)
    client.force_login(user)
    return client


def test_api_needs_sign_in():
    assert APIClient().get("/api/tickets/").status_code == 403


def test_create_list_and_scope(alice, bob):
    r = api(alice).post("/api/tickets/", {"title": "Laptop", "description": "No sound", "priority": 4}, format="json")
    assert r.status_code == 201
    assert r.data["priority"] == Ticket.Priority.HIGH  # urgent is for agents to set
    assert r.data["requester"] == "alice"

    services.open_ticket(bob, title="Bob's", description="x", priority=2)
    titles = [t["title"] for t in api(alice).get("/api/tickets/").data["results"]]
    assert titles == ["Laptop"]


def test_agent_updates_and_requester_cannot(alice, agent):
    t = services.open_ticket(alice, title="Phone", description="x", priority=2)
    assert api(alice).patch(f"/api/tickets/{t.pk}/", {"status": "closed"}, format="json").status_code == 403

    r = api(agent).patch(f"/api/tickets/{t.pk}/", {"status": "resolved", "assignee": "agent"}, format="json")
    assert r.status_code == 200 and r.data["status"] == "resolved" and r.data["assignee"] == "agent"

    r = api(agent).patch(f"/api/tickets/{t.pk}/", {"status": "in_progress"}, format="json")
    assert r.status_code == 400  # resolved can only go back to open or to closed


def test_comments_respect_internal_flag(alice, agent):
    t = services.open_ticket(alice, title="Phone", description="x", priority=2)
    api(agent).post(f"/api/tickets/{t.pk}/comments/", {"body": "note", "internal": True}, format="json")
    api(agent).post(f"/api/tickets/{t.pk}/comments/", {"body": "reply"}, format="json")

    assert [c["body"] for c in api(alice).get(f"/api/tickets/{t.pk}/comments/").data] == ["reply"]
    assert (
        api(alice).post(f"/api/tickets/{t.pk}/comments/", {"body": "x", "internal": True}, format="json").status_code
        == 403
    )


def test_session_api_enforces_csrf(alice):
    r = api(alice, csrf=True).post("/api/tickets/", {"title": "x", "description": "y"}, format="json")
    assert r.status_code == 403
