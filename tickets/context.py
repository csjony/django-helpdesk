from django.conf import settings

from .demo import DEMO_USERS


def demo(request):
    """Lets templates show the demo banner and sign-in buttons on the public demo."""
    return {"demo_users": DEMO_USERS if settings.HELPDESK_DEMO else {}}
