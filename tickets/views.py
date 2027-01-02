import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, F, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import demo, help, reports, services
from .forms import CommentForm, RatingForm, TicketForm, TicketUpdateForm
from .models import Article, Category, Macro, Ticket
from .permissions import is_agent, visible_comments, visible_tickets

QUEUES = {
    "mine": "My tickets",
    "unassigned": "Unassigned",
    "attention": "Needs attention",
    "waiting": "Waiting on requester",
    "open": "All open",
    "solved": "Solved",
    "all": "Everything",
}


def _agent_only(request) -> None:
    if not is_agent(request.user):
        raise Http404


def _number(text: str) -> int | None:
    """A whole number from a URL, or None. isdigit() alone also accepts "²", and 30 digits don't fit a key."""
    return int(text) if text.isascii() and text.isdigit() and len(text) < 16 else None


def _context(request, **extra) -> dict:
    agent = is_agent(request.user)
    ctx = {"is_agent": agent, "layout": "base_agent.html" if agent else "base_customer.html", **extra}
    if agent:
        ctx["queues"] = reports.queue_counts(request.user)
    return ctx


@login_required
def home(request):
    if is_agent(request.user):
        return render(
            request, "tickets/dashboard.html", _context(request, d=reports.dashboard(request.user), page="home")
        )
    tickets = visible_tickets(request.user).select_related("category").order_by("-updated_at")
    active = [t for t in tickets if t.is_active]
    done = [t for t in tickets if not t.is_active]
    to_rate = [t for t in done if t.rating is None]
    return render(
        request,
        "tickets/customer_home.html",
        _context(
            request,
            active=active,
            done=done[:20],
            to_rate=to_rate[:3],
            popular=Article.objects.order_by("-views")[:5],
            page="home",
        ),
    )


@login_required
def ticket_list(request):
    agent = is_agent(request.user)
    # Replies per ticket for the list; requesters never count the agents' internal notes.
    replies = Count("comments") if agent else Count("comments", filter=Q(comments__internal=False))
    tickets = (
        visible_tickets(request.user).select_related("category", "requester", "assignee").annotate(replies=replies)
    )
    view = request.GET.get("view", "mine" if agent else "all")
    if view not in QUEUES:
        view = "all"
    now = timezone.now()
    if agent:
        active = tickets.filter(status__in=Ticket.ACTIVE)
        if view == "mine":
            tickets = active.filter(assignee=request.user).exclude(status=Ticket.Status.WAITING)
        elif view == "unassigned":
            tickets = active.filter(assignee__isnull=True)
        elif view == "attention":
            tickets = tickets.filter(Ticket.due_before(now + timedelta(hours=1)))
        elif view == "waiting":
            tickets = active.filter(status=Ticket.Status.WAITING)
        elif view == "open":
            tickets = active
        elif view == "solved":
            tickets = tickets.filter(status__in=[Ticket.Status.RESOLVED, Ticket.Status.CLOSED]).order_by("-resolved_at")
    q = request.GET.get("q", "").strip()
    if q:
        tickets = tickets.filter(
            Q(title__icontains=q)
            | Q(description__icontains=q)
            | Q(requester__first_name__icontains=q)
            | Q(requester__last_name__icontains=q)
            | (Q(pk=number) if (number := _number(q.lstrip("#"))) else Q())
        )
    if cat := _number(request.GET.get("category", "")):
        tickets = tickets.filter(category_id=cat)
    rows = list(tickets[:200])
    if agent and view in ("mine", "unassigned", "attention", "open"):
        # Most urgent deadline first, then priority.
        far = now + timedelta(days=3650)
        rows.sort(key=lambda t: ((s := t.sla_state(now)) and s["due"] or far, -t.priority))
    return render(
        request,
        "tickets/list.html",
        _context(
            request,
            tickets=rows,
            view=view,
            title=QUEUES[view] if agent else "My tickets",
            q=q,
            categories=Category.objects.all(),
            category=request.GET.get("category", ""),
            page="list",
        ),
    )


@login_required
def ticket_create(request):
    form = TicketForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ticket = services.open_ticket(request.user, **form.cleaned_data, key=request.POST.get("key", "")[:64] or None)
        messages.success(request, f"Thanks. Ticket #{ticket.pk} is open, and we'll reply here.")
        return redirect(ticket)
    return render(
        request,
        "tickets/create.html",
        _context(request, form=form, page="new", key=request.POST.get("key", "")[:64] or uuid.uuid4()),
    )


@login_required
def ticket_detail(request, pk: int):
    # get_object_or_404 on the visible set: someone else's ticket is a 404, not a 403,
    # so ticket numbers don't reveal what exists.
    return _detail(request, get_object_or_404(visible_tickets(request.user).select_related("category"), pk=pk))


def _latest_reply(comments) -> int:
    return max((c.pk for c in comments if not c.internal), default=0)


def _detail(request, ticket: Ticket, draft: dict | None = None):
    agent = is_agent(request.user)
    comments = list(visible_comments(request.user, ticket))
    timeline = [{"kind": "comment", "at": c.created_at, "c": c} for c in comments]
    ctx = {"ticket": ticket, "page": "list", "key": uuid.uuid4(), "draft": draft or {}, "seen": _latest_reply(comments)}
    if agent:
        timeline += [{"kind": "event", "at": e.created_at, "e": e} for e in ticket.events.exclude(kind="opened")]
        ctx["update_form"] = TicketUpdateForm(
            initial={
                "status": ticket.status,
                "priority": ticket.priority,
                "assignee": ticket.assignee,
                "category": ticket.category,
            }
        )
        ctx["macros"] = Macro.objects.all()
        ctx["others"] = (
            Ticket.objects.filter(requester=ticket.requester).exclude(pk=ticket.pk).order_by("-created_at")[:5]
        )
        ctx["requester_stats"] = {
            "total": Ticket.objects.filter(requester=ticket.requester).count(),
            "ratings": list(
                Ticket.objects.filter(requester=ticket.requester, rating__isnull=False).values_list("rating", flat=True)
            ),
        }
    else:
        ctx["rating_form"] = RatingForm()
        ctx["articles"] = help.suggest(f"{ticket.title} {ticket.description}", limit=2) if ticket.is_active else []
    timeline.sort(key=lambda x: x["at"])
    ctx["timeline"] = timeline
    return render(request, "tickets/detail.html", _context(request, **ctx))


@login_required
@require_POST
def ticket_comment(request, pk: int):
    ticket = get_object_or_404(visible_tickets(request.user).select_related("category"), pk=pk)
    form = CommentForm(request.POST)
    agent = is_agent(request.user)
    draft = {k: request.POST.get(k, "") for k in ("body", "internal", "set_status")}
    if not form.is_valid():
        messages.error(request, next(iter(form.errors.values()))[0] if draft["body"] else "Please write a message.")
        return _detail(request, ticket, draft)
    data = form.cleaned_data
    internal = data["internal"] and agent
    # Two agents answering the same customer: whoever sends second sees the first answer before
    # theirs goes out. What they wrote stays in the box, and sending again sends it.
    newest = ticket.comments.filter(internal=False).exclude(author=request.user).order_by("-pk").first()
    seen = _number(request.POST.get("seen", ""))
    if agent and not internal and seen is not None and newest and newest.pk > seen:
        who = newest.author.get_full_name() or newest.author.get_username()
        messages.error(request, f"{who} replied while you were writing. Yours isn't sent yet: read it, then send.")
        return _detail(request, ticket, draft)
    try:
        services.add_comment(
            request.user,
            ticket,
            body=data["body"],
            internal=internal,
            set_status=(data["set_status"] or None) if agent else None,
            key=request.POST.get("key", "")[:64] or None,
        )
        messages.success(request, "Note added." if internal else "Reply sent.")
    except ValidationError as e:
        messages.error(request, e.messages[0])
        return _detail(request, ticket, draft)
    return redirect(ticket)


@login_required
@require_POST
def ticket_update(request, pk: int):
    ticket = get_object_or_404(visible_tickets(request.user), pk=pk)
    form = TicketUpdateForm(request.POST)
    if form.is_valid():
        # Only what this person changed is saved. The form carries every field, so saving all of
        # them would put back whatever a colleague changed after this page was opened.
        data = {name: form.cleaned_data[name] for name in form.changed_data}
        try:
            services.update_ticket(
                request.user,
                ticket,
                **data,
                unassign="assignee" in data and data["assignee"] is None,
                clear_category="category" in data and data["category"] is None,
                expected={name: form.seen(name) for name in data},
            )
            messages.success(request, "Ticket updated.")
        except ValidationError as e:
            messages.error(request, e.messages[0])
    else:
        messages.error(request, "Please check the fields.")
    return redirect(ticket)


@login_required
@require_POST
def ticket_macro(request, pk: int, macro_id: int):
    _agent_only(request)
    ticket = get_object_or_404(Ticket, pk=pk)
    macro = get_object_or_404(Macro, pk=macro_id)
    try:
        services.apply_macro(request.user, ticket, macro)
        messages.success(request, f"Sent “{macro.title}”.")
    except ValidationError as e:
        messages.error(request, e.messages[0])
    return redirect(ticket)


@login_required
@require_POST
def ticket_rate(request, pk: int):
    ticket = get_object_or_404(visible_tickets(request.user), pk=pk)
    form = RatingForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Pick between 1 and 5 stars.")
        return redirect(ticket)
    try:
        services.rate_ticket(
            request.user, ticket, rating=form.cleaned_data["rating"], comment=form.cleaned_data["comment"]
        )
        messages.success(request, "Thanks for rating the answer. It helps us improve.")
    except (ValidationError, PermissionDenied) as e:
        messages.error(request, getattr(e, "messages", [str(e)])[0] or "You can't rate this ticket.")
    return redirect(ticket)


@login_required
def report_view(request):
    _agent_only(request)
    days = _number(request.GET.get("days", "30"))
    days = days if days in (7, 30, 90) else 30
    return render(request, "tickets/reports.html", _context(request, r=reports.report(days), page="reports"))


@login_required
def help_index(request):
    q = request.GET.get("q", "").strip()
    articles = (
        help.suggest(q, limit=10)
        if q
        else Article.objects.select_related("category").order_by("category__name", "title")
    )
    # Topics as collections, each with how many articles it holds, like a help centre's front page.
    topics = Category.objects.annotate(n=Count("articles")).filter(n__gt=0)
    return render(request, "tickets/help.html", _context(request, articles=articles, q=q, topics=topics, page="help"))


@login_required
def article(request, slug: str):
    a = get_object_or_404(Article.objects.select_related("category"), slug=slug)
    Article.objects.filter(pk=a.pk).update(views=F("views") + 1)
    related = Article.objects.filter(category=a.category).exclude(pk=a.pk)[:3]
    return render(request, "tickets/article.html", _context(request, a=a, related=related, page="help"))


@login_required
@require_POST
def article_helpful(request, slug: str):
    a = get_object_or_404(Article, slug=slug)
    Article.objects.filter(pk=a.pk).update(helpful=F("helpful") + 1)
    messages.success(request, "Glad it helped.")
    return redirect(a)


@login_required
def help_suggest(request):
    """Articles that match what someone is typing into a new ticket."""
    found = help.suggest(request.GET.get("q", ""), limit=3)
    return JsonResponse(
        {
            "articles": [
                {"title": a.title, "url": a.get_absolute_url(), "category": a.category.name if a.category else ""}
                for a in found
            ]
        }
    )


@require_POST
def demo_sign_in(request, who: str):
    """One-click sign-in as a demo person. Exists only on the public demo."""
    if not settings.HELPDESK_DEMO or who not in demo.DEMO_USERS:
        raise Http404
    user = get_object_or_404(User, username=demo.DEMO_USERS[who]["username"])
    login(request, user)
    return redirect("home")
