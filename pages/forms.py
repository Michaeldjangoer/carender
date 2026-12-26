from django import forms

from .models import ContactMessage


class ContactForm(forms.ModelForm):
    name = forms.CharField(
        max_length=120,
        label="Your name",
        widget=forms.TextInput(
            attrs={
                "class": "field-input",
                "maxlength": 120,
                "autocomplete": "name",
                "placeholder": "How should we address you?",
            }
        ),
    )
    email = forms.EmailField(
        max_length=254,
        label="Email address",
        widget=forms.EmailInput(
            attrs={
                "class": "field-input",
                "maxlength": 254,
                "autocomplete": "email",
                "placeholder": "you@example.com",
            }
        ),
    )
    subject = forms.CharField(
        max_length=200,
        label="Subject",
        widget=forms.TextInput(
            attrs={
                "class": "field-input",
                "maxlength": 200,
                "placeholder": "What is this about?",
            }
        ),
    )
    message = forms.CharField(
        max_length=2000,
        label="Message",
        widget=forms.Textarea(
            attrs={
                "class": "field-input",
                "maxlength": 2000,
                "rows": 6,
                "placeholder": "Tell us what you think, report a bug or ask a question.",
            }
        ),
    )

    class Meta:
        model = ContactMessage
        fields = ("name", "email", "subject", "message")
