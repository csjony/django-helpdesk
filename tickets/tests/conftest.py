import pytest
from django.contrib.auth.models import Group, User

from tickets.permissions import AGENT_GROUP


@pytest.fixture(autouse=True)
def _plain_http_cookies(settings):
    # The test client talks plain HTTP, so secure-only cookies would never be sent back.
    settings.SESSION_COOKIE_SECURE = False
    settings.CSRF_COOKIE_SECURE = False


@pytest.fixture
def agent(db):
    user = User.objects.create_user("agent", password="pw-agent-123")
    group, _ = Group.objects.get_or_create(name=AGENT_GROUP)
    user.groups.add(group)
    return user


@pytest.fixture
def alice(db):
    return User.objects.create_user("alice", password="pw-alice-123")


@pytest.fixture
def bob(db):
    return User.objects.create_user("bob", password="pw-bob-123")
