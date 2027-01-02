from django import forms
from django.contrib.auth import get_user_model

from .models import Category, Ticket
from .permissions import AGENT_GROUP


class TicketForm(forms.ModelForm):
    class Meta:
        model = Ticket
        fields = ["title", "category", "priority", "description"]
        labels = {"title": "Subject", "category": "Topic", "description": "What's happening?"}
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "One line about the problem", "autocomplete": "off"}),
            "description": forms.Textarea(
                attrs={"rows": 7, "placeholder": "What did you try, what did you expect, and what happened instead?"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = Category.objects.all()
        self.fields["category"].empty_label = "Not sure"
        # Customers can't pick urgent; agents raise it during triage.
        self.fields["priority"].choices = [c for c in Ticket.Priority.choices if c[0] != Ticket.Priority.URGENT]


class CommentForm(forms.Form):
    body = forms.CharField(widget=forms.Textarea(attrs={"rows": 5}), max_length=10_000)
    internal = forms.BooleanField(required=False, label="Internal note (agents only)")
    set_status = forms.ChoiceField(choices=[("", "Keep the status")] + list(Ticket.Status.choices[:4]), required=False)


class TicketUpdateForm(forms.Form):
    """Each field also carries what it was when the page was opened (show_hidden_initial), so the view
    can tell what this person changed from what was already there."""

    status = forms.ChoiceField(choices=Ticket.Status.choices)
    priority = forms.TypedChoiceField(choices=Ticket.Priority.choices, coerce=int)
    category = forms.ModelChoiceField(queryset=Category.objects.none(), required=False, empty_label="None")
    assignee = forms.ModelChoiceField(queryset=get_user_model().objects.none(), required=False, empty_label="Nobody")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = Category.objects.all()
        self.fields["assignee"].queryset = (
            get_user_model().objects.filter(groups__name=AGENT_GROUP, is_active=True).order_by("first_name", "username")
        )
        self.fields["assignee"].label_from_instance = lambda u: u.get_full_name() or u.username
        for field in self.fields.values():
            field.show_hidden_initial = True

    def seen(self, name: str):
        """The field's value when the page was opened."""
        raw = self.data.get(self.add_initial_prefix(name), "")
        try:
            return self.fields[name].clean(raw)
        except forms.ValidationError:
            return None


class RatingForm(forms.Form):
    rating = forms.TypedChoiceField(choices=[(i, i) for i in range(1, 6)], coerce=int)
    comment = forms.CharField(max_length=500, required=False)
