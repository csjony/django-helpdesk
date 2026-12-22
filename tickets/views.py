from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import demo, services
from .forms import CommentForm, TicketForm, TicketUpdateForm
from .models import Ticket
from .permissions import is_agent, visible_comments, visible_tickets


@login_required
def ticket_list(request):
    tickets = visible_tickets(request.user)
    status = request.GET.get("status")
    if status in Ticket.Status.values:
        tickets = tickets.filter(status=status)
    if request.GET.get("mine") and is_agent(request.user):
        tickets = tickets.filter(assignee=request.user)
    return render(
        request,
        "tickets/list.html",
        {"tickets": tickets[:200], "statuses": Ticket.Status.choices, "is_agent": is_agent(request.user)},
    )


@login_required
def ticket_create(request):
    form = TicketForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ticket = services.open_ticket(request.user, **form.cleaned_data)
        messages.success(request, "Ticket created. We'll get back to you here.")
        return redirect(ticket)
    return render(request, "tickets/create.html", {"form": form})


@login_required
def ticket_detail(request, pk: int):
    # get_object_or_404 on the visible set: someone else's ticket is a 404, not a 403,
    # so ticket numbers don't reveal what exists.
    ticket = get_object_or_404(visible_tickets(request.user), pk=pk)
    agent = is_agent(request.user)
    update_form = (
        TicketUpdateForm(initial={"status": ticket.status, "priority": ticket.priority, "assignee": ticket.assignee})
        if agent
        else None
    )
    return render(
        request,
        "tickets/detail.html",
        {
            "ticket": ticket,
            "comments": visible_comments(request.user, ticket),
            "comment_form": CommentForm(),
            "update_form": update_form,
            "is_agent": agent,
        },
    )


@login_required
@require_POST
def ticket_comment(request, pk: int):
    ticket = get_object_or_404(visible_tickets(request.user), pk=pk)
    form = CommentForm(request.POST)
    if form.is_valid():
        try:
            services.add_comment(request.user, ticket, **form.cleaned_data)
        except ValidationError as e:
            messages.error(request, e.messages[0])
    else:
        messages.error(request, "Please write a message.")
    return redirect(ticket)


@login_required
@require_POST
def ticket_update(request, pk: int):
    ticket = get_object_or_404(visible_tickets(request.user), pk=pk)
    form = TicketUpdateForm(request.POST)
    if form.is_valid():
        data = form.cleaned_data
        try:
            services.update_ticket(
                request.user,
                ticket,
                status=data["status"],
                priority=data["priority"],
                assignee=data["assignee"],
                unassign=data["assignee"] is None,
            )
            messages.success(request, "Ticket updated.")
        except ValidationError as e:
            messages.error(request, e.messages[0])
    else:
        messages.error(request, "Please check the fields.")
    return redirect(ticket)


@require_POST
def demo_sign_in(request, who: str):
    """One-click sign-in as a demo person. Exists only on the public demo."""
    if not settings.HELPDESK_DEMO or who not in demo.DEMO_USERS:
        raise Http404
    user = get_object_or_404(User, username=demo.DEMO_USERS[who]["username"])
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return redirect("ticket-list")
