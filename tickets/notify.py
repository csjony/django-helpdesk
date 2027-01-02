"""Who gets an e-mail about what, and sending them."""

import logging
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser
from django.core.mail import EmailMessage
from django.db import connection, transaction
from django.utils import timezone

from .models import Notification, Ticket

log = logging.getLogger(__name__)

# A few minutes at first, then longer: 8 tries over about two days.
RETRY = [timedelta(minutes=m) for m in (1, 5, 30, 120, 360, 720, 1440)]
# A sender that dies mid-way lets go of its message after this long.
CLAIM = timedelta(minutes=5)


def queue(ticket: Ticket, to: AbstractBaseUser | None, actor: AbstractBaseUser | None, what: str, text: str) -> None:
    """Called inside the transaction that makes the change. Nobody is told about their own doing."""
    if to is None or to == actor or not to.is_active or not to.email or not settings.HELPDESK_EMAIL:
        return
    link = f"{settings.SITE_URL}{ticket.get_absolute_url()}"
    # Titles come from customers; a line break in one must not start a new mail header.
    title = " ".join(ticket.title.split())
    Notification.objects.create(
        ticket=ticket,
        recipient=to,
        subject=f"[#{ticket.pk}] {title}",
        body=f"{what}\n\n{text}\n\n{link}\n" if text else f"{what}\n\n{link}\n",
    )


def _claim() -> Notification | None:
    """Takes the next message that is due. Several senders can run at once: a claimed message moves
    its next try on, and rows another sender holds are skipped."""
    with transaction.atomic():
        due = Notification.objects.filter(next_try_at__lte=timezone.now()).order_by("next_try_at")
        skip = connection.features.has_select_for_update_skip_locked
        n = due.select_for_update(skip_locked=skip).first()
        if n is not None:
            n.attempts += 1
            n.next_try_at = timezone.now() + CLAIM
            n.save(update_fields=["attempts", "next_try_at"])
    return n


def send_due() -> tuple[int, int]:
    """Sends everything that is due; returns how many went out and how many failed."""
    sent = failed = 0
    while (n := _claim()) is not None:
        # The same Message-ID on every try, so a mail that went out just before a crash is
        # recognised as the same one by the mailbox that gets it twice.
        host = settings.SITE_URL.split("//")[-1].split(":")[0]
        mail = EmailMessage(
            n.subject, n.body, to=[n.recipient.email], headers={"Message-ID": f"<helpdesk-{n.pk}@{host}>"}
        )
        try:
            mail.send()
        except Exception as error:  # noqa: BLE001 (whatever the mail server did, the message waits for its next try)
            failed += 1
            tries = n.attempts - 1
            n.next_try_at = timezone.now() + RETRY[tries] if tries < len(RETRY) else None
            n.last_error = f"{type(error).__name__}: {error}"[:300]
            n.save(update_fields=["next_try_at", "last_error"])
            log.warning("Notification %s failed on try %s: %s", n.pk, n.attempts, n.last_error)
        else:
            sent += 1
            n.sent_at, n.next_try_at, n.last_error = timezone.now(), None, ""
            n.save(update_fields=["sent_at", "next_try_at", "last_error"])
    return sent, failed
