from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone


class Category(models.Model):
    """What a ticket is about: decides the colour in lists and the help articles suggested."""

    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(max_length=60, unique=True)
    colour = models.CharField(max_length=7, default="#6b6684")

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self) -> str:
        return self.name


class Ticket(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        IN_PROGRESS = "in_progress", "In progress"
        WAITING = "waiting", "Waiting on requester"
        RESOLVED = "resolved", "Resolved"
        CLOSED = "closed", "Closed"

    class Priority(models.IntegerChoices):
        LOW = 1, "Low"
        NORMAL = 2, "Normal"
        HIGH = 3, "High"
        URGENT = 4, "Urgent"

    class Channel(models.TextChoices):
        WEB = "web", "Web form"
        EMAIL = "email", "E-mail"
        API = "api", "API"

    # Which statuses each status may move to. Closed is final; a requester reopens a
    # resolved ticket by replying, which moves it back to open.
    TRANSITIONS = {
        Status.OPEN: {Status.IN_PROGRESS, Status.WAITING, Status.RESOLVED, Status.CLOSED},
        Status.IN_PROGRESS: {Status.OPEN, Status.WAITING, Status.RESOLVED},
        Status.WAITING: {Status.OPEN, Status.IN_PROGRESS, Status.RESOLVED},
        Status.RESOLVED: {Status.OPEN, Status.CLOSED},
        Status.CLOSED: set(),
    }
    ACTIVE = (Status.OPEN, Status.IN_PROGRESS, Status.WAITING)

    # Service levels per priority: (first reply, resolution), in wall-clock hours.
    SLA_HOURS = {Priority.URGENT: (1, 8), Priority.HIGH: (4, 24), Priority.NORMAL: (8, 48), Priority.LOW: (24, 120)}

    title = models.CharField(max_length=200)
    description = models.TextField(max_length=10_000)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN, db_index=True)
    priority = models.PositiveSmallIntegerField(choices=Priority.choices, default=Priority.NORMAL)
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True, related_name="tickets")
    channel = models.CharField(max_length=10, choices=Channel.choices, default=Channel.WEB)
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="requested_tickets")
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="assigned_tickets"
    )
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    # Service level: due times move forward while the ticket waits on the requester.
    first_response_at = models.DateTimeField(null=True, blank=True)
    first_response_due = models.DateTimeField(null=True, blank=True)
    resolution_due = models.DateTimeField(null=True, blank=True)
    paused_since = models.DateTimeField(null=True, blank=True)
    # How long the clock has stood still in all, so a new priority doesn't forget it.
    paused_total = models.DurationField(default=timedelta)

    # Chosen by whoever sends the form or the API call: the same key again is the same ticket.
    key = models.CharField(max_length=64, null=True, blank=True, editable=False)  # noqa: DJ001 (null: no key)

    # The requester's rating once it's resolved: 1 (bad) to 5 (great).
    rating = models.PositiveSmallIntegerField(null=True, blank=True)
    rating_comment = models.CharField(max_length=500, blank=True)
    rated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-priority", "created_at"]
        indexes = [models.Index(fields=["assignee", "status"]), models.Index(fields=["status", "resolution_due"])]
        constraints = [models.UniqueConstraint(fields=["requester", "key"], name="uq_ticket_requester_key")]

    def __str__(self) -> str:
        return f"#{self.pk} {self.title}"

    def get_absolute_url(self) -> str:
        return reverse("ticket-detail", args=[self.pk])

    @property
    def is_active(self) -> bool:
        return self.status in self.ACTIVE

    def can_move_to(self, status: str) -> bool:
        return status == self.status or status in self.TRANSITIONS[self.status]

    def move_to(self, status: str, now=None) -> None:
        if not self.can_move_to(status):
            raise ValidationError(
                f"A ticket can't go from {self.get_status_display().lower()} to {self.Status(status).label.lower()}."
            )
        now = now or timezone.now()
        if status == self.status:
            return
        # The clock runs only while the ticket is with support. Waiting on the requester stops it,
        # and so does being solved: someone who writes back a week later hasn't made it a week late.
        stopped = self.paused_since or self.resolved_at
        if stopped and (self.status == self.Status.WAITING or status in self.ACTIVE):
            paused = now - stopped
            self.paused_total += paused
            if self.resolution_due:
                self.resolution_due += paused
            if self.first_response_due and not self.first_response_at:
                self.first_response_due += paused
        self.paused_since = now if status == self.Status.WAITING else None
        if status == self.Status.RESOLVED:
            self.resolved_at = now
        elif status in self.ACTIVE:
            self.resolved_at = None
        self.status = status

    def set_service_level(self) -> None:
        """Due times from the priority, counted from when the ticket was opened, plus the time the
        clock stood still. A first reply that was already given keeps the target it was given under."""
        first, resolve = self.SLA_HOURS[self.Priority(self.priority)]
        if not self.first_response_at:
            self.first_response_due = self.created_at + timedelta(hours=first) + self.paused_total
        self.resolution_due = self.created_at + timedelta(hours=resolve) + self.paused_total

    @classmethod
    def due_before(cls, at) -> Q:
        """Active tickets whose next deadline falls before `at`: sla_state() as a database filter."""
        running = Q(status__in=[cls.Status.OPEN, cls.Status.IN_PROGRESS])
        reply = Q(first_response_at__isnull=True, first_response_due__lte=at)
        fix = Q(resolution_due__lte=at) & (Q(first_response_at__isnull=False) | Q(first_response_due__isnull=True))
        return running & (reply | fix)

    # ---- service level as people read it ----
    def _due(self, now=None) -> tuple[str, object] | None:
        """The deadline that matters now: the first reply until there is one, then resolution."""
        if not self.is_active or self.status == self.Status.WAITING:
            return None
        if not self.first_response_at and self.first_response_due:
            return "reply", self.first_response_due
        if self.resolution_due:
            return "resolve", self.resolution_due
        return None

    def sla_state(self, now=None) -> dict | None:
        now = now or timezone.now()
        due = self._due(now)
        if due is None:
            return None
        kind, at = due
        left = at - now
        if left.total_seconds() < 0:
            state = "breached"
        elif left <= timedelta(hours=1):
            state = "soon"
        else:
            state = "ok"
        return {"kind": kind, "due": at, "state": state, "seconds": int(left.total_seconds())}

    @property
    def sla(self) -> dict | None:
        return self.sla_state()

    def first_response_met(self) -> bool | None:
        if not self.first_response_due:
            return None
        at = self.first_response_at or timezone.now()
        return at <= self.first_response_due

    def resolution_met(self) -> bool | None:
        if not self.resolution_due or not self.resolved_at:
            return None
        return self.resolved_at <= self.resolution_due


class Comment(models.Model):
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    body = models.TextField(max_length=10_000)
    # Internal notes are for agents only and never shown to the requester.
    internal = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)
    key = models.CharField(max_length=64, null=True, blank=True, editable=False)  # noqa: DJ001 (null: no key)

    class Meta:
        ordering = ["created_at"]
        constraints = [models.UniqueConstraint(fields=["author", "key"], name="uq_comment_author_key")]

    def __str__(self) -> str:
        return f"Comment on #{self.ticket_id} by {self.author}"


class Event(models.Model):
    """What happened to a ticket, in plain words, for the timeline. Agents only."""

    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    kind = models.CharField(max_length=20)
    message = models.CharField(max_length=300)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at"]

    def __str__(self) -> str:
        return self.message


class Macro(models.Model):
    """A saved reply agents use for common questions, optionally moving the ticket on."""

    title = models.CharField(max_length=80, unique=True)
    body = models.TextField(max_length=5_000, help_text="Use {name} for the requester's first name.")
    set_status = models.CharField(max_length=20, choices=Ticket.Status.choices, blank=True)

    class Meta:
        ordering = ["title"]

    def __str__(self) -> str:
        return self.title


class Article(models.Model):
    """A help article: suggested while someone writes a ticket, so they may not need one."""

    title = models.CharField(max_length=160)
    slug = models.SlugField(max_length=160, unique=True)
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True, related_name="articles")
    body = models.TextField()
    keywords = models.CharField(
        max_length=300, blank=True, help_text="Extra words people use for this, space separated."
    )
    views = models.PositiveIntegerField(default=0)
    helpful = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["title"]

    def __str__(self) -> str:
        return self.title

    def get_absolute_url(self) -> str:
        return reverse("article", args=[self.slug])


class Notification(models.Model):
    """An e-mail that is due. Written in the same transaction as the change it tells about, and sent
    afterwards by `manage.py send_notifications`, so a mail server that is down loses nothing and
    never holds up a reply."""

    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="notifications")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    subject = models.CharField(max_length=250)
    body = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)
    sent_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    # Null once it is sent or given up on.
    next_try_at = models.DateTimeField(default=timezone.now, null=True, blank=True, db_index=True)
    last_error = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self) -> str:
        return f"{self.subject} to {self.recipient}"


class SignInFailure(models.Model):
    """Recent wrong passwords per user name, so guessing can be slowed down."""

    name_hash = models.CharField(max_length=64)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [models.Index(fields=["name_hash", "at"])]

    def __str__(self) -> str:
        return f"{self.name_hash[:8]} at {self.at}"
