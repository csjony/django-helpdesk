"""The app inside a visitor's browser (demo/), where Python runs as WebAssembly.

Same apps, middleware, CSRF checks and views as the server. Only what a browser tab cannot have is
different: the page itself serves the fonts, cookies never cross a network, and the data is a SQLite
file built by demo/build.py.
"""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "browser-copy-made-up-data-only")
os.environ.setdefault("DB_ENGINE", "sqlite")
os.environ.setdefault("HELPDESK_DEMO", "true")
os.environ.setdefault("DJANGO_SSL_REDIRECT", "false")
os.environ.setdefault("LOG_LEVEL", "ERROR")
# The browser's event loop is always running, and there is only one thread, so Django's guard doesn't apply.
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")

from .settings import *  # noqa: E402, F403
from .settings import MIDDLEWARE as SERVER_MIDDLEWARE  # noqa: E402

ALLOWED_HOSTS = ["helpdesk.example"]
MIDDLEWARE = [m for m in SERVER_MIDDLEWARE if not m.startswith("whitenoise.")]
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = False
