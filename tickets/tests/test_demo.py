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
    call_command("seed_demo")  # running it again replaces, it does not pile up
    assert Ticket.objects.count() == 7

    page = client.get(reverse("login")).content.decode()
    assert "Sign in as Maria, a customer" in page and "Sign in as Sam, a support agent" in page

    assert client.get(reverse("demo-sign-in", args=["agent"])).status_code == 405  # POST only
    assert client.post(reverse("demo-sign-in", args=["customer"])).status_code == 302
    customer_view = client.get(reverse("ticket-list")).content.decode()
    assert "Can&#x27;t download last month&#x27;s invoice" in customer_view
    assert "Password reset email never arrives" not in customer_view  # someone else's ticket

    client.post(reverse("logout"))
    client.post(reverse("demo-sign-in", args=["agent"]))
    agent_view = client.get(reverse("ticket-list")).content.decode()
    assert "Password reset email never arrives" in agent_view


@pytest.mark.django_db
def test_demo_people_cannot_sign_in_with_a_password(client, settings):
    settings.HELPDESK_DEMO = True
    call_command("seed_demo")
    assert not client.login(username="sam", password="")
