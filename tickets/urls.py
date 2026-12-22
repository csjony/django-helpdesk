from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views
from .api import TicketViewSet

router = DefaultRouter()
router.register("tickets", TicketViewSet, basename="api-ticket")

urlpatterns = [
    path("", views.ticket_list, name="ticket-list"),
    path("tickets/new/", views.ticket_create, name="ticket-create"),
    path("tickets/<int:pk>/", views.ticket_detail, name="ticket-detail"),
    path("tickets/<int:pk>/comment/", views.ticket_comment, name="ticket-comment"),
    path("tickets/<int:pk>/update/", views.ticket_update, name="ticket-update"),
    path("demo/<str:who>/", views.demo_sign_in, name="demo-sign-in"),
    path("api/", include(router.urls)),
]
