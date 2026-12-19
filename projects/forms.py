from django import forms

from .models import Project

INPUT_CLASS = "field-input"


class ProjectForm(forms.ModelForm):
    class Meta:
        model = Project
        fields = ("title", "summary", "visibility")
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "class": INPUT_CLASS,
                    "maxlength": 160,
                    "placeholder": "e.g. 1970s Le Mans concept",
                }
            ),
            "summary": forms.Textarea(
                attrs={
                    "class": INPUT_CLASS,
                    "rows": 4,
                    "maxlength": 600,
                    "placeholder": "What is this project about? Tools, goal, inspiration…",
                }
            ),
            "visibility": forms.Select(attrs={"class": INPUT_CLASS}),
        }
        help_texts = {
            "visibility": "Private projects and their items are only visible to you.",
        }

    def clean_title(self):
        title = self.cleaned_data.get("title", "").strip()
        if not title:
            raise forms.ValidationError("Please enter a project title.")
        return title
