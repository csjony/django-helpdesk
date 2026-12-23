import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse

from tickets.models import Ticket


@pytest.mark.django_db
def test_demo_sign_in_and_seed_are_off_by_default(client):
    assert client.post(reverse("demo-sign-in", args=["agent"])).status_code == 404
    with pytest.raises(CommandError):
        call_command("seed_demo")


@pytest.mark.django_db
def test_the_demo_loads_people_and_tickets_and_signs_in_with_one_click(client, settings):
    settings.HELPDESK_DEMO = True
    call_command("seed_demo")
    count = Ticket.objects.count()
    call_command("seed_demo")  # running it again replaces, it does not pile up
    assert Ticket.objects.count() == count > 150
    active = Ticket.objects.filter(status__in=Ticket.ACTIVE)
    states = {t.sla_state()["state"] for t in active if t.sla_state()}
    assert {"breached", "soon", "ok"} <= states  # the queue shows every kind of deadline
    assert Ticket.objects.filter(rating__isnull=False).count() > 50

    page = client.get(reverse("login")).content.decode()
    assert "Maria Lopez" in page and "Sam Okafor" in page

    assert client.get(reverse("demo-sign-in", args=["agent"])).status_code == 405  # POST only
    assert client.post(reverse("demo-sign-in", args=["customer"])).status_code == 302
    customer_view = client.get(reverse("home")).content.decode()
    assert "Notes not syncing between devices" in customer_view
    assert "is resolved" in customer_view  # her answered ticket asks for a rating
    others = Ticket.objects.exclude(requester__username="maria").first()
    assert client.get(reverse("ticket-detail", args=[others.pk])).status_code == 404

    client.post(reverse("logout"))
    client.post(reverse("demo-sign-in", args=["agent"]))
    dashboard = client.get(reverse("home")).content.decode()
    assert "Past their deadline" in dashboard
    assert client.get(reverse("reports")).status_code == 200


@pytest.mark.django_db
def test_demo_people_cannot_sign_in_with_a_password(client, settings):
    settings.HELPDESK_DEMO = True
    call_command("seed_demo")
    assert not client.login(username="sam", password="")
