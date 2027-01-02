from django.apps import AppConfig


class TicketsConfig(AppConfig):
    name = "tickets"

    def ready(self):
        from . import auth  # noqa: F401 (connects the sign-in signals)
