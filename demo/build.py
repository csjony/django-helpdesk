"""Builds the copy of the app that runs in a visitor's browser.

Writes, into <out>/py: the seeded database, a zip of this app with Django and the REST framework, and the
first pages already rendered (first.json), so the desk is on screen before Python has started.

    python demo/build.py <out>          # needs Django, djangorestframework and tzdata installed
"""

import importlib.util
import json
import os
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
out = Path(sys.argv[1]).resolve() / "py"
out.mkdir(parents=True, exist_ok=True)
db = out / "db.sqlite3"
db.unlink(missing_ok=True)
sys.path[:0] = [str(ROOT), str(ROOT / "demo")]
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings_browser"
os.environ["SQLITE_PATH"] = str(db)

import django  # noqa: E402

django.setup()

from desk import Desk  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.db import connection  # noqa: E402
from django.utils import timezone  # noqa: E402

from tickets.demo import DEMO_USERS  # noqa: E402

call_command("migrate", verbosity=0)
call_command("setup_roles", verbosity=0)
now = timezone.now()
call_command("seed_demo", verbosity=0)

# The pages a visitor can reach in two clicks, as each demo person sees them.
LINK = re.compile(r'<a [^>]*href="(/[^"#]*)"')
SAME = re.compile(r"<style>.*?</style>|<svg [^>]*?display:none.*?</svg>|<svg hidden.*?</svg>", re.S)
desk = Desk()
same: list[str] = []
people = {}
for who, user in DEMO_USERS.items():
    desk.sign_in(who)
    pages: dict[str, str] = {}
    todo = [("/", 0)]
    while todo:
        url, depth = todo.pop(0)
        if url in pages or url.startswith(("/admin", "/api", "/demo")):
            continue
        r = desk.go(who, "GET", url)
        assert r["status"] == 200, (who, url, r["status"])
        html = r["body"]
        # The stylesheet and the icons are the same on every page, so they are kept once.
        for part in SAME.findall(html):
            if part not in same:
                same.append(part)
            html = html.replace(part, f"<!--same {same.index(part)}-->")
        pages[url] = html
        if depth < (1 if who == "lead" else 2):
            todo += [(u.replace("&amp;", "&"), depth + 1) for u in LINK.findall(html)]
    people[who] = {
        "name": f"{user['first_name']} {user['last_name']}",
        "cookies": {k: m.value for k, m in desk.clients[who].cookies.items()},
        "pages": pages,
    }
    print(who, len(pages), "pages")
# The ticket the page suggests answering: Maria's, open and with Sam.
from tickets.models import Ticket  # noqa: E402

ours = Ticket.objects.filter(requester__username="maria", assignee__username="sam", status__in=Ticket.ACTIVE)
tryout = ours.exclude(status=Ticket.Status.WAITING).first() or ours.first()
(out / "first.json").write_text(
    json.dumps({"at": now.isoformat(), "try": f"/tickets/{tryout.pk}/", "same": same, "people": people})
)
connection.close()

# Django and friends, without what this app never opens: translations, maps, the other databases.
SKIP = re.compile(r"/(gis|static|jinja2|postgres|flatpages|mysql|oracle|postgresql|locale|__pycache__)/")
ENGLISH = re.compile(r"/conf/locale/(en|__init__)")
KEEP = {".py", ".html", ".txt", ".gz", ".mo"}
with zipfile.ZipFile(out / "app.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for package in ("django", "rest_framework", "asgiref", "sqlparse", "tzdata"):
        folder = Path(importlib.util.find_spec(package).origin).parent
        for f in sorted(folder.rglob("*")):
            name = f"{package}/{f.relative_to(folder)}"
            wanted = f.suffix in KEEP and (ENGLISH.search(name) or not SKIP.search(name))
            if f.is_file() and "__pycache__" not in name and (wanted or package == "tzdata"):
                z.write(f, name)
    for pattern in ("config/*.py", "templates/**/*.*", "tickets/**/*.py"):
        for f in sorted(ROOT.glob(pattern)):
            if "tests" not in f.parts:
                z.write(f, f.relative_to(ROOT))
    z.write(ROOT / "demo/desk.py", "desk.py")
for f in sorted(out.iterdir()):
    print(f"{f.name}: {f.stat().st_size / 1e6:.2f} MB")
