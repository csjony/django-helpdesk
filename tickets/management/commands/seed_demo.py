from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from tickets import demo


class Command(BaseCommand):
    help = "Replaces all tickets with the public demo data. Runs only with HELPDESK_DEMO=true."

    def handle(self, *args, **options):
        if not settings.HELPDESK_DEMO:
            raise CommandError("This deletes every ticket. It only runs with HELPDESK_DEMO=true.")
        demo.seed()
        self.stdout.write("Demo data loaded.")
