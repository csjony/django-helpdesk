# django-helpdesk

A support desk in Django, on MySQL. Customers open tickets, find help articles while they write and rate the answer; agents work queues sorted by deadline, answer with saved replies, leave internal notes and see how the team is doing. Every ticket has a first-reply and a resolution deadline from its priority, and the clock stops while support waits on the customer. There's a server-rendered site and a REST API that share the same rules.

> Portfolio project, built with AI-assisted engineering.

## Demo

**[Open the live app](https://helpdesk-demo-eykj.onrender.com/)**: runs on a free server that sleeps when idle, so the first visit can take about a minute. The data is made up and resets when it restarts.

**[See it working](https://csjony.github.io/django-helpdesk/)**: screenshots taken by CI from the running app, as a customer and as an agent.

![An agent's dashboard](https://csjony.github.io/django-helpdesk/shots/dashboard.png)

The public demo runs with `HELPDESK_DEMO=true`: support for Lumen Notes, a made-up note-taking app, with four agents, 28 customers, six weeks of tickets with replies, internal notes and ratings, and today's queue built so that some deadlines have passed and some are close, all around the moment the server starts (on SQLite, on a free server whose disk resets). The sign-in page offers one-click sign-in as Maria, a customer, or Sam and Priya, agents. Without that flag none of this exists.

```bash
docker build -t helpdesk .
docker run -p 8000:8000 -e HELPDESK_DEMO=true -e DB_ENGINE=sqlite -e DJANGO_SSL_REDIRECT=false \
  -e DJANGO_SECRET_KEY=$(openssl rand -hex 32) -e DJANGO_ALLOWED_HOSTS=localhost helpdesk
```

## What it shows

- **Service levels.** Each priority has a first-reply and a resolution target (urgent: 1 hour and 8 hours; low: 24 hours and 5 days). Deadlines show on every ticket as "Reply due in 35m" or "Fix overdue 2h", queues sort by them, and the dashboard counts what is late. Moving a ticket to *waiting on requester* stops the clock; when the customer replies, the deadlines move on by however long they took. Only a public reply from an agent counts as the first response.
- **Queues for agents.** My tickets, needs attention (late or due within the hour), unassigned, waiting on requester, all open and solved, with search and topic filters. New tickets go to the agent with the fewest open tickets.
- **Saved replies.** Agents pick a saved reply, see it in the reply box with the customer's name filled in and the status it sets, edit it and send.
- **Ratings.** Once a ticket is resolved, the customer rates the answer from 1 to 5 stars with an optional comment, once.
- **Help centre.** Articles by topic, searchable, with "was this helpful". While a customer types a new ticket, matching articles appear beside the form.
- **Reports.** First reply against target by priority, share of tickets answered and solved on time, ratings with recent comments, each agent's load, speed and ratings, and tickets by topic and channel, for 7, 30 or 90 days.
- **A timeline per ticket.** Every assignment, status and priority change is recorded in plain words beside the conversation, for agents.

- **Roles.** Requesters see only their own tickets. Agents (the `agents` group) see everything, assign, change status and priority, and add internal notes that requesters never see. Someone else's ticket answers 404, so ticket numbers don't reveal what exists.
- **A status workflow.** Open, in progress, waiting on requester, resolved, closed, with allowed moves defined in one place. Closed is final; a reply from the requester reopens a resolved or waiting ticket.
- **One service layer.** `tickets/services.py` holds every change, with row locks (`select_for_update`) so two agents updating the same ticket don't trample each other. The HTML views and the API both call it.
- **CSRF protection, tested.** Every form carries Django's CSRF token, and the API uses session auth, which enforces CSRF on writes. Tests send posts without a token and check they're refused.
- **Production settings.** Configuration from environment variables, secure and HttpOnly cookies, HSTS, HTTPS redirect behind a proxy, `X-Frame-Options: DENY`, and `manage.py check --deploy` run in CI.
- **MySQL and SQLite.** MySQL 8.4 with utf8mb4 and strict mode in production; SQLite for a quick local run. CI runs the tests on both.
- **Tooling.** pytest with pytest-django, Ruff for lint and format, a Docker image served by Gunicorn, and Compose for MySQL plus the app.

## Run it

Quickest, with SQLite:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
export DJANGO_DEBUG=true DB_ENGINE=sqlite
python manage.py migrate
python manage.py setup_roles
python manage.py createsuperuser
python manage.py runserver
```

With MySQL in Docker:

```bash
DJANGO_SECRET_KEY=$(python -c 'import secrets; print(secrets.token_urlsafe(50))') docker compose up --build
```

Settings are in `.env.example`. To make someone an agent, add them to the `agents` group in `/admin/`.

## Tests

```bash
DB_ENGINE=sqlite pytest            # or point DB_* at a MySQL 8.4 server
ruff check . && ruff format --check .
```

## API

Session-authenticated, under `/api/`:

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/tickets/?status=` | anyone signed in | Your tickets, or all of them for agents |
| POST | `/api/tickets/` | anyone signed in | Open a ticket (`title`, `description`, `priority`) |
| GET | `/api/tickets/{id}/` | owner or agent | One ticket |
| PATCH | `/api/tickets/{id}/` | agents | Change `status`, `priority` or `assignee` |
| GET, POST | `/api/tickets/{id}/comments/` | owner or agent | Read or add replies; `internal: true` for agents only |
| POST | `/api/tickets/{id}/rate/` | the requester | Rate a resolved ticket (`rating` 1 to 5, `comment`) |

Tickets in the API carry their topic, channel, deadlines and current service-level state.

## Layout

```
config/                  settings from the environment, URLs
tickets/models.py        tickets, comments, events, saved replies, articles, the status workflow and service levels
tickets/permissions.py   who sees what
tickets/services.py      every change, with locking and a timeline entry
tickets/reports.py       dashboard and report numbers
tickets/help.py          matching help articles to what someone writes
tickets/views.py         server-rendered pages
tickets/api.py           Django REST framework API
tickets/tests/           services, views and API tests
templates/               plain HTML templates
```
