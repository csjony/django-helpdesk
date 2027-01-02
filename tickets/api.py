from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from . import services
from .models import Category, Comment, Ticket
from .permissions import visible_comments, visible_tickets


class CommentSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source="author.username", read_only=True)

    class Meta:
        model = Comment
        fields = ["id", "author", "body", "internal", "created_at"]
        read_only_fields = ["id", "author", "created_at"]


class TicketSerializer(serializers.ModelSerializer):
    requester = serializers.CharField(source="requester.username", read_only=True)
    assignee = serializers.CharField(source="assignee.username", read_only=True, default=None)
    category = serializers.SlugRelatedField(
        slug_field="slug", queryset=Category.objects.all(), required=False, allow_null=True
    )
    sla = serializers.SerializerMethodField()

    def get_sla(self, t: Ticket) -> dict | None:
        s = t.sla_state()
        return None if s is None else {"due": s["due"], "kind": s["kind"], "state": s["state"]}

    class Meta:
        model = Ticket
        fields = [
            "id",
            "title",
            "description",
            "status",
            "priority",
            "category",
            "channel",
            "requester",
            "assignee",
            "created_at",
            "updated_at",
            "first_response_due",
            "first_response_at",
            "resolution_due",
            "resolved_at",
            "rating",
            "sla",
        ]
        read_only_fields = [
            "id",
            "status",
            "channel",
            "requester",
            "assignee",
            "created_at",
            "updated_at",
            "first_response_due",
            "first_response_at",
            "resolution_due",
            "resolved_at",
            "rating",
        ]


class TicketUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Ticket.Status.choices, required=False)
    priority = serializers.ChoiceField(choices=Ticket.Priority.choices, required=False)
    assignee = serializers.SlugRelatedField(
        slug_field="username", queryset=get_user_model().objects.all(), required=False, allow_null=True
    )


def _call(fn, *args, **kwargs):
    """Turns the service layer's Django errors into API errors."""
    try:
        return fn(*args, **kwargs)
    except DjangoPermissionDenied as e:
        raise PermissionDenied(str(e) or None) from e
    except DjangoValidationError as e:
        raise ValidationError({"detail": e.messages}) from e


def _key(request) -> str | None:
    """A client that retries sends the same Idempotency-Key, and gets the first result back."""
    key = request.headers.get("Idempotency-Key", "").strip()
    if len(key) > 64:
        raise ValidationError({"detail": "Idempotency-Key can have up to 64 characters."})
    return key or None


class TicketViewSet(mixins.CreateModelMixin, mixins.RetrieveModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = TicketSerializer

    def get_queryset(self):
        qs = visible_tickets(self.request.user)
        if (s := self.request.query_params.get("status")) in Ticket.Status.values:
            qs = qs.filter(status=s)
        return qs

    def perform_create(self, serializer):
        d = serializer.validated_data
        serializer.instance = services.open_ticket(
            self.request.user,
            title=d["title"],
            description=d["description"],
            priority=d.get("priority", 2),
            category=d.get("category"),
            channel=Ticket.Channel.API,
            key=_key(self.request),
        )

    def partial_update(self, request, pk=None):
        ticket = self.get_object()
        body = TicketUpdateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        d = body.validated_data
        ticket = _call(
            services.update_ticket,
            request.user,
            ticket,
            status=d.get("status"),
            priority=d.get("priority"),
            assignee=d.get("assignee"),
            unassign="assignee" in d and d["assignee"] is None,
        )
        return Response(TicketSerializer(ticket).data)

    @action(detail=True, methods=["get", "post"])
    def comments(self, request, pk=None):
        ticket = self.get_object()
        if request.method == "GET":
            return Response(CommentSerializer(visible_comments(request.user, ticket), many=True).data)
        body = CommentSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        comment = _call(
            services.add_comment,
            request.user,
            ticket,
            body=body.validated_data["body"],
            internal=body.validated_data.get("internal", False),
            key=_key(request),
        )
        return Response(CommentSerializer(comment).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def rate(self, request, pk=None):
        """The requester rates a resolved ticket, 1 to 5."""
        ticket = self.get_object()
        body = RatingSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        ticket = _call(services.rate_ticket, request.user, ticket, **body.validated_data)
        return Response(TicketSerializer(ticket).data)


class RatingSerializer(serializers.Serializer):
    rating = serializers.IntegerField(min_value=1, max_value=5)
    comment = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
