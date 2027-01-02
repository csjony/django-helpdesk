import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from tickets.notify import send_due


class Command(BaseCommand):
    help = "Sends the e-mails that are due. With --loop it keeps running and looks every few seconds."

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true")

    def handle(self, *args, **options):
        while True:
            sent, failed = send_due()
            if sent or failed:
                self.stdout.write(f"{sent} sent, {failed} failed")
            if not options["loop"]:
                return
            close_old_connections()
            time.sleep(5)
