from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand

from tickets.permissions import AGENT_GROUP


class Command(BaseCommand):
    help = "Creates the agents group. Add support staff to it in the admin."

    def handle(self, *args, **options):
        _, created = Group.objects.get_or_create(name=AGENT_GROUP)
        self.stdout.write("Created the agents group." if created else "The agents group already exists.")
