from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User

INPUT_CLASS = "field-input"


class RegisterForm(UserCreationForm):
    email = forms.EmailField(
        required=False,
        widget=forms.EmailInput(attrs={"class": INPUT_CLASS, "autocomplete": "email"}),
        help_text="Optional, but useful for account recovery later.",
    )
    display_name = forms.CharField(
        required=False,
        max_length=80,
        label="Display name",
        widget=forms.TextInput(
            attrs={"class": INPUT_CLASS, "placeholder": "How your name appears on CDSM"}
        ),
    )

    class Meta:
        model = User
        fields = ("username", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {"class": INPUT_CLASS, "autocomplete": "username"}
        )
        self.fields["password1"].widget.attrs.update(
            {"class": INPUT_CLASS, "autocomplete": "new-password"}
        )
        self.fields["password2"].widget.attrs.update(
            {"class": INPUT_CLASS, "autocomplete": "new-password"}
        )

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            user.email = self.cleaned_data.get("email", "")
            user.save(update_fields=["email"])
            profile = user.profile
            profile.display_name = self.cleaned_data.get("display_name", "")
            profile.save(update_fields=["display_name"])
        return user


class StyledLoginForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {"class": INPUT_CLASS, "autocomplete": "username", "autofocus": True}
        )
        self.fields["password"].widget.attrs.update(
            {"class": INPUT_CLASS, "autocomplete": "current-password"}
        )
