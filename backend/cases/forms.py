from django import forms

from accounts.forms import CHECK, INPUT
from legal.topics import topic_choices
from legal.questions import Question

from .models import Case, DataRequest, Evidence, Mandate

SHA = forms.CharField(required=False, max_length=64, widget=forms.HiddenInput(attrs={"data-sha-target": "1"}))


class NewCaseForm(forms.Form):
    title = forms.CharField(max_length=120, required=False, label="Short title (optional)",
                            widget=forms.TextInput(attrs={"class": INPUT, "placeholder": "e.g. Letter from my employer"}))
    story = forms.CharField(min_length=20, max_length=8000, label="What happened?",
                            widget=forms.Textarea(attrs={"class": INPUT, "rows": 7,
                                                         "placeholder": "Describe it in your own words: what happened, when, and who is involved. You can also press Speak and tell it."}))
    language = forms.ChoiceField(choices=Case.Language.choices, initial="en", label="Language for your summary",
                                 widget=forms.Select(attrs={"class": INPUT}))
    city = forms.CharField(max_length=80, initial="Berlin", label="Your city", widget=forms.TextInput(attrs={"class": INPUT}))
    document = forms.FileField(required=False, label="Upload the letter (optional)",
                               widget=forms.ClearableFileInput(attrs={"class": INPUT, "accept": ".pdf,.png,.jpg,.jpeg,.txt", "data-hash-file": "1"}))
    client_sha256 = SHA


class StoryForm(forms.Form):
    title = forms.CharField(max_length=120, widget=forms.TextInput(attrs={"class": INPUT}))
    story = forms.CharField(min_length=20, max_length=8000, widget=forms.Textarea(attrs={"class": INPUT, "rows": 6}))
    case_type = forms.ChoiceField(required=False, label="What is this about?",
                                  widget=forms.Select(attrs={"class": INPUT}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["case_type"].choices = [("", "Not sure — suggest a topic for me")] + topic_choices()


def answers_form(questions: list[Question], data=None, initial=None) -> forms.Form:
    fields = {}
    for q in questions:
        common = {"label": q.label, "required": False, "help_text": q.help}
        if q.kind == "date":
            fields[q.key] = forms.DateField(widget=forms.DateInput(attrs={"type": "date", "class": INPUT}, format="%Y-%m-%d"), **common)
        elif q.kind == "number":
            fields[q.key] = forms.DecimalField(min_value=0, max_digits=10, decimal_places=2, widget=forms.NumberInput(attrs={"class": INPUT, "step": "0.01"}), **common)
        elif q.kind == "choice":
            fields[q.key] = forms.ChoiceField(choices=[("", "—")] + list(q.choices), widget=forms.Select(attrs={"class": INPUT}), **common)
        elif q.kind == "longtext":
            fields[q.key] = forms.CharField(max_length=2000, widget=forms.Textarea(attrs={"class": INPUT, "rows": 3}), **common)
        else:
            fields[q.key] = forms.CharField(max_length=200, widget=forms.TextInput(attrs={"class": INPUT}), **common)
    form_class = type("AnswersForm", (forms.Form,), fields)
    return form_class(data=data, initial=initial, prefix="a")


def clean_answers(form, questions: list[Question]) -> dict:
    out = {}
    for q in questions:
        value = form.cleaned_data.get(q.key)
        if q.kind == "number" and value is not None:
            value = float(value)
        out[q.key] = value
    return out


class UploadForm(forms.Form):
    document = forms.FileField(widget=forms.ClearableFileInput(attrs={"class": INPUT, "accept": ".pdf,.png,.jpg,.jpeg,.txt", "data-hash-file": "1"}))
    doc_type = forms.ChoiceField(choices=Evidence.DocType.choices, label="What is it?", widget=forms.Select(attrs={"class": INPUT}))
    client_sha256 = SHA


class ShareForm(forms.Form):
    lawyer = forms.IntegerField(widget=forms.HiddenInput)
    scope = forms.MultipleChoiceField(choices=Mandate.SCOPES, initial=["summary", "documents", "messages"],
                                      widget=forms.CheckboxSelectMultiple(attrs={"class": CHECK}))
    consent = forms.BooleanField(label="I agree that this lawyer may see the parts I selected, to decide whether to take my case and to work on it.",
                                 widget=forms.CheckboxInput(attrs={"class": CHECK}))

    def clean_scope(self):
        scope = self.cleaned_data["scope"]
        if "summary" not in scope:
            raise forms.ValidationError("The lawyer needs at least the case summary to decide.")
        return scope


class ShareManyForm(ShareForm):
    """Same choices (what may they see, consent) for several lawyers at once; the lawyers come as repeated `lawyer` boxes."""
    lawyer = None


class MessageForm(forms.Form):
    body = forms.CharField(max_length=4000, widget=forms.Textarea(attrs={"class": INPUT, "rows": 2, "placeholder": "Write a message…"}))


class DeleteCaseForm(forms.Form):
    confirm = forms.CharField(label='Type DELETE to confirm', widget=forms.TextInput(attrs={"class": INPUT, "autocomplete": "off"}))

    def clean_confirm(self):
        if self.cleaned_data["confirm"].strip() != "DELETE":
            raise forms.ValidationError("Type DELETE in capital letters.")
        return "DELETE"


class DataRequestForm(forms.Form):
    kind = forms.ChoiceField(choices=DataRequest.Kind.choices, widget=forms.Select(attrs={"class": INPUT}))
    note = forms.CharField(required=False, max_length=500, widget=forms.Textarea(attrs={"class": INPUT, "rows": 2}))
