<div align="center">

# Helpdesk

**A support desk in Django and MySQL: SLA clocks that pause while waiting on the customer, agent queues, saved replies, help articles and reports.**

<p><a href="https://csjony.github.io/django-helpdesk/"><img alt="Demo: opens now" src="https://img.shields.io/badge/Demo-opens%20now-0f766e?style=for-the-badge"></a>
<a href="https://helpdesk-demo-eykj.onrender.com/"><img alt="Live app: may take a minute to wake" src="https://img.shields.io/badge/Live%20app-may%20take%20a%20minute%20to%20wake-1e293b?style=for-the-badge"></a></p>

<p><a href="https://github.com/csjony/django-helpdesk/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/csjony/django-helpdesk/actions/workflows/ci.yml/badge.svg"></a>
<a href="https://github.com/csjony/django-helpdesk/actions/workflows/pages.yml"><img alt="Demo site build" src="https://github.com/csjony/django-helpdesk/actions/workflows/pages.yml/badge.svg"></a><br>
<img alt="Python" src="https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white">
<img alt="Django 6.1" src="https://img.shields.io/badge/Django%206.1-092E20?style=flat-square&logo=django&logoColor=white">
<img alt="Django REST framework" src="https://img.shields.io/badge/Django%20REST%20framework-A30000?style=flat-square">
<img alt="MySQL" src="https://img.shields.io/badge/MySQL-4479A1?style=flat-square&logo=mysql&logoColor=white">
<img alt="pytest" src="https://img.shields.io/badge/pytest-0A9EDC?style=flat-square&logo=pytest&logoColor=white">
<img alt="Docker" src="https://img.shields.io/badge/Docker-2496ED?style=flat-square&logo=docker&logoColor=white">
<img alt="license MIT" src="https://img.shields.io/badge/license%20MIT-64748b?style=flat-square"></p>

</div>

> Portfolio project, built with AI-assisted engineering.

![Helpdesk walkthrough: the dashboard, a ticket with a saved reply, the same ticket as the customer, a new ticket with help articles, and the reports](docs/walkthrough.gif)

The demo opens at once and is the real app: Python and Django run in your browser on a made-up support desk, so replies, notes and status changes work. Reload to start again.

## For reviewers

**What it shows, in 30 seconds**

- Business rules in a service layer, not in views: SLA deadlines per priority, a clock that stops while support waits on the customer, and least-busy assignment.
- Permissions in one module: customers only ever see their own tickets, and internal notes never reach them, in the site and the API alike.
- Server-rendered Django pages and a DRF API sharing the same rules.
- Two agents on one ticket: saving one field never undoes a colleague's change, a second answer waits until the first was read, and a double click sends once.
- E-mails written in the same transaction as the change and sent by a separate process, so a mail server that is down loses nothing.
- Tests for services, views, permissions and the API.

**Code worth reading**

| File | Why |
| --- | --- |
| [`tickets/services.py`](tickets/services.py) | Opening, replying, updating and rating tickets, with the audit trail |
| [`tickets/models.py`](tickets/models.py) | SLA state: deadlines per priority and the paused clock |
| [`tickets/notify.py`](tickets/notify.py) | The e-mail outbox: claiming, sending, retrying |
| [`tickets/tests/test_together.py`](tickets/tests/test_together.py) | Two agents, double clicks, retries, the clock and a mail server that is down |
| [`tickets/permissions.py`](tickets/permissions.py) | Who can see which tickets and comments |
| [`tickets/api.py`](tickets/api.py) | The REST API on the same rules |
| [`tickets/reports.py`](tickets/reports.py) | Team reports computed with the ORM |
| [`tickets/tests/test_services.py`](tickets/tests/test_services.py) | Tests for the rules above |

## Demo

**[Open the desk](https://csjony.github.io/django-helpdesk/)**: answer Maria's ticket as Sam, then switch to Maria and read it.

There is no server behind that page. It loads Python as WebAssembly ([Pyodide](https://pyodide.org)), Django and this repository's code into a worker, and every click and form goes through the same URLs, views, CSRF checks and permissions, on SQLite. The first pages are rendered ahead by [`demo/build.py`](demo/build.py), so the desk shows while Python starts, which takes a few seconds. [A check in CI](.github/scripts/desk.mjs) works a ticket from both sides on a desktop and a phone.

**[Open the hosted server](https://helpdesk-demo-eykj.onrender.com/)**: the same app on a free server that sleeps when idle, so the first visit can take about a minute.

[![Sam's dashboard: what is late, what is due and the last two weeks](https://csjony.github.io/django-helpdesk/shots/desk.png)](https://csjony.github.io/django-helpdesk/)

The hosted demo runs with `HELPDESK_DEMO=true`: support for Lumen Notes, a made-up note-taking app, with four agents, 28 customers, six weeks of tickets with replies, internal notes and ratings, and today's queue built so that some deadlines have passed and some are close, all around the moment the server starts (on SQLite, on a free server whose disk resets). The sign-in page offers one-click sign-in as Maria, a customer, or Sam and Priya, agents. Without that flag none of this exists.

```bash
docker build -t helpdesk .
docker run -p 8000:8000 -e HELPDESK_DEMO=true -e DB_ENGINE=sqlite -e DJANGO_SSL_REDIRECT=false \
  -e DJANGO_SECRET_KEY=$(openssl rand -hex 32) -e DJANGO_ALLOWED_HOSTS=localhost helpdesk
```

## What it shows

- **Service levels.** Each priority has a first-reply and a resolution target (urgent: 1 hour and 8 hours; low: 24 hours and 5 days). Deadlines show on every ticket as "Reply due in 35m" or "Fix overdue 2h", queues sort by them, and the dashboard counts what is late. Moving a ticket to *waiting on requester* stops the clock; when the customer replies, the deadlines move on by however long they took. Being solved stops the clock too, so a customer who writes back a week later hasn't made the ticket a week late, and a new priority keeps the time already spent waiting. Only a public reply from an agent counts as the first response.
- **Queues for agents.** My tickets, needs attention (late or due within the hour), unassigned, waiting on requester, all open and solved, with search and topic filters. New tickets go to the agent with the fewest open tickets.
- **Saved replies.** Agents pick a saved reply, see it in the reply box with the customer's name filled in and the status it sets, edit it and send.
- **Ratings.** Once a ticket is resolved, the customer rates the answer from 1 to 5 stars with an optional comment, once.
- **Help centre.** Articles by topic, searchable, with "was this helpful". While a customer types a new ticket, matching articles appear beside the form.
- **E-mail.** Customers hear that their ticket arrived and when someone replies; agents hear about new tickets, assignments, notes and customers who wrote back. Nobody is told about their own doing, and internal notes never go to a customer. Messages wait in the database until `manage.py send_notifications --loop` sends them, with retries over two days; a crash can send one twice, with the same Message-ID, but never lose one. Replying by e-mail isn't built: replies go through the site.
- **Reports.** First reply against target by priority, share of tickets answered and solved on time, ratings with recent comments, each agent's load, speed and ratings, and tickets by topic and channel, for 7, 30 or 90 days.
- **A timeline per ticket.** Every assignment, status and priority change is recorded in plain words beside the conversation, for agents.

- **Roles.** Requesters see only their own tickets. Agents (the `agents` group) see everything, assign, change status and priority, and add internal notes that requesters never see. Someone else's ticket answers 404, so ticket numbers don't reveal what exists.
- **A status workflow.** Open, in progress, waiting on requester, resolved, closed, with allowed moves defined in one place. Closed is final; a reply from the requester reopens a resolved or waiting ticket.
- **One service layer.** `tickets/services.py` holds every change, with row locks (`select_for_update`). The ticket form sends what it showed along with what changed, so only the changed fields are saved, and if a colleague changed the same one in the meantime nothing is saved and the page says so. The HTML views and the API both call it.
- **CSRF protection, tested.** Every form carries Django's CSRF token, and the API uses session auth, which enforces CSRF on writes. Tests send posts without a token and check they're refused.
- **Safe to repeat.** Every form carries a one-time key, and the API takes an `Idempotency-Key` header: a double click or a retry gets the first result back.
- **Sign-in.** After 10 wrong passwords in 15 minutes, sign-in for that name pauses, in the site and the admin. The count is in the database, so every server process shares it. The price of counting per name is that someone can pause another person's sign-in on purpose.
- **Content-Security-Policy.** Scripts run only with the page's own nonce, so text a customer sends can't become code in an agent's browser.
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

That also starts the mail sender and a local mailbox that catches every e-mail: http://localhost:8025.

Settings are in `.env.example`. To make someone an agent, add them to the `agents` group in `/admin/`.

## Tests

```bash
DB_ENGINE=sqlite pytest            # or point DB_* at a MySQL 8.4 server
ruff check . && ruff format --check .
```

## API

Session-authenticated, under `/api/`. `POST` takes an optional `Idempotency-Key` header.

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
tickets/notify.py        e-mails: who hears about what, and sending them
tickets/auth.py          pausing sign-in after wrong passwords
tickets/reports.py       dashboard and report numbers
tickets/help.py          matching help articles to what someone writes
tickets/views.py         server-rendered pages
tickets/api.py           Django REST framework API
tickets/tests/           services, views and API tests
templates/               plain HTML templates
demo/                    the copy that runs in the browser: build, Python worker, page
```
