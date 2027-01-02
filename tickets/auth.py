"""Slows down password guessing, for the sign-in page and the admin alike."""

from datetime import timedelta
from hashlib import sha256

from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.core.exceptions import PermissionDenied
from django.dispatch import receiver
from django.utils import timezone

from .models import SignInFailure

MAX_FAILURES = 10
WINDOW = timedelta(minutes=15)


def _hash(username: str) -> str:
    return sha256(username.strip().lower().encode()).hexdigest()


def is_paused(username: str) -> bool:
    since = timezone.now() - WINDOW
    return SignInFailure.objects.filter(name_hash=_hash(username), at__gt=since).count() >= MAX_FAILURES


class PauseAfterFailures(ModelBackend):
    """Django's own check, except that after too many wrong passwords for one name it refuses
    before any password is looked at, right or wrong. The count is in the
    database, so every server process shares it."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username and is_paused(username):
            raise PermissionDenied
        return super().authenticate(request, username=username, password=password, **kwargs)


@receiver(user_login_failed)
def remember_failure(sender, credentials, **kwargs):
    username = credentials.get("username")
    # Attempts made during a pause aren't counted, or the pause would never end.
    if username and not is_paused(username):
        SignInFailure.objects.filter(at__lte=timezone.now() - WINDOW).delete()
        SignInFailure.objects.create(name_hash=_hash(username))


@receiver(user_logged_in)
def forget_failures(sender, user, **kwargs):
    SignInFailure.objects.filter(name_hash=_hash(user.get_username())).delete()
