"""Passes the browser's clicks and forms to Django and hands back the page, with cookies kept per person."""

import json
import re
from http.cookies import SimpleCookie

from django.test import Client

HOST = "helpdesk.example"


class Desk:
    """One Django test client per demo person, with CSRF checks on, so every form still needs its token."""

    def __init__(self, cookies: dict[str, dict[str, str]] | None = None):
        self.clients: dict[str, Client] = {}
        for who, jar in (cookies or {}).items():
            self.clients[who] = self._client()
            self.clients[who].cookies = SimpleCookie(jar)

    @staticmethod
    def _client() -> Client:
        return Client(enforce_csrf_checks=True, headers={"host": HOST}, raise_request_exception=False)

    def sign_in(self, who: str) -> None:
        """The same one-click sign-in the demo's login page offers."""
        c = self.clients[who] = self._client()
        page = c.get("/login/").content.decode()
        token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page)[1]
        r = c.post(f"/demo/{who}/", {"csrfmiddlewaretoken": token})
        assert r.status_code == 302, r.status_code

    def go(self, who: str, method: str, url: str, body: str = "") -> dict:
        if who not in self.clients:
            self.sign_in(who)
        c = self.clients[who]
        if method == "POST":
            r = c.post(url, body, content_type="application/x-www-form-urlencoded")
        else:
            r = c.get(url)
        for _ in range(5):
            if r.status_code not in (301, 302):
                break
            url = r["Location"]
            r = c.get(url)
        return {"status": r.status_code, "url": url, "body": r.content.decode()}

    def go_json(self, *args) -> str:
        return json.dumps(self.go(*args))
