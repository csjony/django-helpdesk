"""Two people on one ticket, double clicks, retries, and the e-mails that follow."""

from datetime import timedelta

import pytest
from django.contrib.auth.models import Group, User
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from tickets import notify, services
from tickets.models import Comment, Notification, Ticket
from tickets.permissions import AGENT_GROUP
from tickets.tests.test_views import fields

pytestmark = pytest.mark.django_db


@pytest.fixture
def priya(agent):
    user = User.objects.create_user("priya", email="priya@desk.example", password="pw-priya-123", first_name="Priya")
    user.groups.add(Group.objects.get(name=AGENT_GROUP))
    return user


@pytest.fixture
def ticket(alice, agent):
    User.objects.filter(pk=alice.pk).update(email="alice@example.com")
    User.objects.filter(pk=agent.pk).update(email="agent@desk.example")
    alice.refresh_from_db()
    agent.refresh_from_db()
    return services.open_ticket(alice, title="Printer jam", description="Paper stuck", priority=2)


def browser(user) -> Client:
    c = Client()
    c.force_login(user)
    return c


# ---- two agents, one ticket ----


def test_saving_one_field_keeps_what_a_colleague_changed(ticket, agent, priya):
    sam = browser(agent)
    open_page = fields(sam, ticket)  # Sam opens the ticket...
    services.update_ticket(priya, ticket, priority=Ticket.Priority.URGENT)  # ...Priya raises it...
    sam.post(reverse("ticket-update", args=[ticket.pk]), {**open_page, "status": "in_progress"})  # ...Sam saves.
    ticket.refresh_from_db()
    assert (ticket.status, ticket.priority) == ("in_progress", Ticket.Priority.URGENT)


def test_changing_the_same_field_says_so_and_saves_nothing(ticket, agent, priya):
    sam = browser(agent)
    open_page = fields(sam, ticket)
    services.update_ticket(priya, ticket, priority=Ticket.Priority.URGENT)
    change = {**open_page, "priority": 1, "status": "in_progress"}
    page = sam.post(reverse("ticket-update", args=[ticket.pk]), change, follow=True).content.decode()
    assert "just changed the priority to Urgent" in page
    ticket.refresh_from_db()
    assert (ticket.status, ticket.priority) == ("open", Ticket.Priority.URGENT)


def test_a_second_answer_waits_until_the_first_was_read(ticket, agent, priya):
    sam = browser(agent)
    url = reverse("ticket-comment", args=[ticket.pk])
    seen = sam.get(reverse("ticket-detail", args=[ticket.pk])).context["seen"]
    services.add_comment(priya, ticket, body="Turn it off and on.")
    r = sam.post(url, {"body": "Open the back <b>cover</b>.", "seen": seen, "key": "a"})
    page = r.content.decode()
    assert "Priya replied while you were writing" in page
    assert "Open the back &lt;b&gt;cover&lt;/b&gt;." in page  # what Sam wrote is still in the box
    assert ticket.comments.count() == 1
    assert sam.post(url, {"body": "Open the back.", "seen": r.context["seen"], "key": "b"}).status_code == 302
    assert ticket.comments.count() == 2


# ---- the same thing sent twice ----


def test_a_double_click_sends_one_reply_and_opens_one_ticket(ticket, alice):
    c = browser(alice)
    url = reverse("ticket-comment", args=[ticket.pk])
    for _ in range(2):
        assert c.post(url, {"body": "Any news?", "key": "k1"}).status_code == 302
    assert Comment.objects.count() == 1
    new = {"title": "Scanner", "description": "Grey pages", "priority": 2, "key": "k2"}
    first, second = (c.post(reverse("ticket-create"), new)["Location"] for _ in range(2))
    assert first == second
    assert Ticket.objects.count() == 2


def test_an_api_retry_gets_the_first_result(alice, agent):
    c = APIClient()
    c.force_login(alice)
    body = {"title": "Laptop", "description": "No sound"}
    ids = {c.post("/api/tickets/", body, headers={"Idempotency-Key": "abc"}).data["id"] for _ in range(3)}
    assert len(ids) == 1
    url = f"/api/tickets/{ids.pop()}/comments/"
    replies = {c.post(url, {"body": "hi"}, headers={"Idempotency-Key": "abc"}).data["id"] for _ in range(3)}
    assert len(replies) == 1
    assert c.post(url, {"body": "hi"}, headers={"Idempotency-Key": "x" * 65}).status_code == 400


# ---- the clock ----


def test_a_new_priority_remembers_the_time_spent_waiting(ticket, agent):
    now = timezone.now()
    ticket.move_to("waiting", now)
    ticket.move_to("open", now + timedelta(hours=10))
    ticket.save()
    ticket = services.update_ticket(agent, ticket, priority=Ticket.Priority.HIGH)
    assert ticket.resolution_due - ticket.created_at == timedelta(hours=24 + 10)
    assert ticket.first_response_due - ticket.created_at == timedelta(hours=4 + 10)


def test_writing_back_a_week_after_the_fix_is_not_a_week_late(ticket):
    now = timezone.now()
    due = ticket.resolution_due
    ticket.move_to("resolved", now)
    ticket.move_to("open", now + timedelta(days=7))
    assert ticket.resolution_due == due + timedelta(days=7)


def test_the_queue_filter_agrees_with_the_badge(alice, agent):
    now = timezone.now()
    for hours_ago in (0, 7.5, 30, 47.5, 60):
        for status in ("open", "waiting", "resolved"):
            for answered in (True, False):
                t = services.open_ticket(alice, title="t", description="d", priority=2)
                t.created_at = now - timedelta(hours=hours_ago)
                t.first_response_at = t.created_at if answered else None
                t.first_response_due = t.created_at + timedelta(hours=8)
                t.resolution_due = t.created_at + timedelta(hours=48)
                t.status = status
                t.save()
    by_badge = {t.pk for t in Ticket.objects.all() if (s := t.sla_state(now)) and s["state"] != "ok"}
    by_query = set(Ticket.objects.filter(Ticket.due_before(now + timedelta(hours=1))).values_list("pk", flat=True))
    assert by_badge == by_query
    assert 0 < len(by_query) < 30


# ---- e-mail ----


def test_who_hears_about_what(ticket, alice, agent, priya):
    notify.send_due()
    assert sorted((m.to[0], m.subject) for m in mail.outbox) == [
        ("agent@desk.example", f"[#{ticket.pk}] Printer jam"),
        ("alice@example.com", f"[#{ticket.pk}] Printer jam"),
    ]
    mail.outbox.clear()
    services.add_comment(priya, ticket, body="The customer is a VIP", internal=True)
    services.add_comment(agent, ticket, body="Open the back cover.")
    services.add_comment(alice, ticket, body="That worked, thanks")
    assert notify.send_due() == (3, 0)
    to_alice = [m for m in mail.outbox if m.to == ["alice@example.com"]]
    assert len(to_alice) == 1 and "Open the back cover." in to_alice[0].body
    assert all("VIP" not in m.body for m in to_alice)
    assert notify.send_due() == (0, 0)


def test_mail_server_down_loses_nothing(ticket, monkeypatch):
    from django.core.mail import EmailMessage

    def refuse(self, *args, **kwargs):
        raise ConnectionRefusedError("no mail server")

    with monkeypatch.context() as m:
        m.setattr(EmailMessage, "send", refuse)
        assert notify.send_due() == (0, 2)
        assert notify.send_due() == (0, 0)  # not hammered: the next try is a minute away
    n = Notification.objects.first()
    assert n.attempts == 1 and "no mail server" in n.last_error
    Notification.objects.update(next_try_at=timezone.now())
    assert notify.send_due() == (2, 0)
    assert mail.outbox[0].extra_headers["Message-ID"] == f"<helpdesk-{n.pk}@localhost>"


def test_a_change_that_fails_sends_nothing(ticket, agent, priya):
    before = Notification.objects.count()
    with pytest.raises(ValidationError):  # the assignment is fine, the status isn't: neither happens
        services.update_ticket(agent, ticket, assignee=priya, status="open", expected={"status": "resolved"})
    assert Notification.objects.count() == before


def test_a_title_cannot_add_mail_headers(alice, agent, ticket):
    t = services.open_ticket(alice, title="Hi\r\nBcc: everyone@example.com", description="x", priority=2)
    assert "\n" not in t.notifications.first().subject
    notify.send_due()


# ---- sign-in ----


def test_guessing_passwords_pauses_sign_in(alice):
    c = Client()
    for _ in range(10):
        assert not c.login(username="alice", password="wrong")
    assert not c.login(username="alice", password="pw-alice-123")
    from tickets.models import SignInFailure

    assert SignInFailure.objects.count() == 10  # tries during the pause don't make it longer
    SignInFailure.objects.update(at=timezone.now() - timedelta(minutes=16))
    assert c.login(username="alice", password="pw-alice-123")


def test_numbers_in_urls_that_are_not_numbers(agent):
    c = browser(agent)
    for q in ("²", "9" * 40, "#12"):
        assert c.get(reverse("ticket-list"), {"q": q, "category": q}).status_code == 200
        assert c.get(reverse("reports"), {"days": q}).status_code == 200


def test_scripts_run_only_with_this_pages_nonce(ticket, agent):
    r = browser(agent).get(reverse("ticket-detail", args=[ticket.pk]))
    nonce = r.headers["Content-Security-Policy"].split("'nonce-")[1].split("'")[0]
    page = r.content.decode()
    assert page.count("<script") == page.count(f'<script nonce="{nonce}"') > 0
    assert "onclick=" not in page and "onchange=" not in page
