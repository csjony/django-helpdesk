from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views
from .api import TicketViewSet

router = DefaultRouter()
router.register("tickets", TicketViewSet, basename="api-ticket")

urlpatterns = [
    path("", views.home, name="home"),
    path("tickets/", views.ticket_list, name="ticket-list"),
    path("tickets/new/", views.ticket_create, name="ticket-create"),
    path("tickets/<int:pk>/", views.ticket_detail, name="ticket-detail"),
    path("tickets/<int:pk>/comment/", views.ticket_comment, name="ticket-comment"),
    path("tickets/<int:pk>/update/", views.ticket_update, name="ticket-update"),
    path("tickets/<int:pk>/macro/<int:macro_id>/", views.ticket_macro, name="ticket-macro"),
    path("tickets/<int:pk>/rate/", views.ticket_rate, name="ticket-rate"),
    path("reports/", views.report_view, name="reports"),
    path("help/", views.help_index, name="help"),
    path("help/suggest/", views.help_suggest, name="help-suggest"),
    path("help/<slug:slug>/", views.article, name="article"),
    path("help/<slug:slug>/helpful/", views.article_helpful, name="article-helpful"),
    path("demo/<str:who>/", views.demo_sign_in, name="demo-sign-in"),
    path("api/", include(router.urls)),
]
