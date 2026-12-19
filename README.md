# django-helpdesk

A support desk web app in Django, on MySQL. People open tickets and talk with support; agents triage, assign and resolve them. There's a server-rendered site and a REST API that share the same rules.

> Portfolio project, built with AI-assisted engineering.

## What it shows

- **Roles.** Requesters see only their own tickets. Agents (the `agents` group) see everything, assign, change status and priority, and add internal notes that requesters never see. Someone else's ticket answers 404, so ticket numbers don't reveal what exists.
- **A status workflow.** Open, in progress, waiting on requester, resolved, closed, with allowed moves defined in one place. Closed is final; a reply from the requester reopens a resolved or waiting ticket.
- **One service layer.** `tickets/services.py` holds every change, with row locks (`select_for_update`) so two agents updating the same ticket don't trample each other. The HTML views and the API both call it.
- **CSRF protection, tested.** Every form carries Django's CSRF token, and the API uses session auth, which enforces CSRF on writes. Tests send posts without a token and check they're refused.
- **Production settings.** Configuration from environment variables, secure and HttpOnly cookies, HSTS, HTTPS redirect behind a proxy, `X-Frame-Options: DENY`, and `manage.py check --deploy` run in CI.
- **MySQL and SQLite.** MySQL 8.4 with utf8mb4 and strict mode in production; SQLite for a quick local run. CI runs the 20 tests on both.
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

## Layout

```
config/                  settings from the environment, URLs
tickets/models.py        tickets, comments, the status workflow
tickets/permissions.py   who sees what
tickets/services.py      every change, with locking
tickets/views.py         server-rendered pages
tickets/api.py           Django REST framework API
tickets/tests/           services, views and API tests
templates/               plain HTML templates
```
