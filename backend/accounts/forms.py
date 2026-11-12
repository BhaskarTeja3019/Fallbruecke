from django import forms
from django.contrib.auth import password_validation

from legal.catalog import AREAS, LANGUAGES

from .models import User

INPUT = "w-full rounded-lg border border-input bg-card px-3 py-2 text-sm shadow-xs focus:outline-none focus:ring-2 focus:ring-ring/50"
CHECK = "size-4 rounded border-input accent-[var(--primary)]"


class SignInForm(forms.Form):
    email = forms.EmailField(widget=forms.EmailInput(attrs={"class": INPUT, "autocomplete": "email", "autofocus": True}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={"class": INPUT, "autocomplete": "current-password"}))


class RegisterForm(forms.Form):
    full_name = forms.CharField(max_length=120, widget=forms.TextInput(attrs={"class": INPUT, "autocomplete": "name"}))
    email = forms.EmailField(widget=forms.EmailInput(attrs={"class": INPUT, "autocomplete": "email"}))
    preferred_language = forms.ChoiceField(choices=list(LANGUAGES.items()), initial="en", widget=forms.Select(attrs={"class": INPUT}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={"class": INPUT, "autocomplete": "new-password"}),
                               help_text="At least 10 characters. Not a common password.")
    password2 = forms.CharField(label="Repeat password", widget=forms.PasswordInput(attrs={"class": INPUT, "autocomplete": "new-password"}))
    accept_notice = forms.BooleanField(
        label="I have read the privacy notice. I understand that Fallbrücke organises my case and does not give legal advice.",
        widget=forms.CheckboxInput(attrs={"class": CHECK}),
    )

    # Law firm fields (only required when registering as a lawyer)
    firm_name = forms.CharField(max_length=160, required=False, widget=forms.TextInput(attrs={"class": INPUT}))
    city = forms.CharField(max_length=80, required=False, initial="Berlin", widget=forms.TextInput(attrs={"class": INPUT}))
    areas = forms.MultipleChoiceField(choices=[(a.code, a.name) for a in AREAS.values()], required=False,
                                      widget=forms.CheckboxSelectMultiple(attrs={"class": CHECK}))
    languages = forms.MultipleChoiceField(choices=list(LANGUAGES.items()), required=False,
                                          widget=forms.CheckboxSelectMultiple(attrs={"class": CHECK}))

    def __init__(self, *args, role="client", **kwargs):
        super().__init__(*args, **kwargs)
        self.role = role

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email=email).exists():
            # Same message whether or not the account exists would be ideal; here we keep it simple but generic.
            raise forms.ValidationError("This email cannot be used. Try signing in instead.")
        return email

    def clean(self):
        data = super().clean()
        if data.get("password") and data.get("password") != data.get("password2"):
            self.add_error("password2", "The passwords do not match.")
        if data.get("password"):
            try:
                password_validation.validate_password(data["password"], User(email=data.get("email", ""), full_name=data.get("full_name", "")))
            except forms.ValidationError as exc:
                self.add_error("password", exc)
        if self.role == "lawyer":
            for field in ("firm_name", "city", "areas", "languages"):
                if not data.get(field):
                    self.add_error(field, "Required for law firms.")
        return data


class LinkedInLawyerForm(forms.Form):
    """Lawyer registration after LinkedIn: no password (LinkedIn is the sign-in), firm details required."""

    full_name = forms.CharField(max_length=120, widget=forms.TextInput(attrs={"class": INPUT, "autocomplete": "name"}))
    preferred_language = forms.ChoiceField(choices=list(LANGUAGES.items()), initial="de", widget=forms.Select(attrs={"class": INPUT}))
    firm_name = forms.CharField(max_length=160, widget=forms.TextInput(attrs={"class": INPUT}))
    city = forms.CharField(max_length=80, initial="Berlin", widget=forms.TextInput(attrs={"class": INPUT}))
    areas = forms.MultipleChoiceField(choices=[(a.code, a.name) for a in AREAS.values()], widget=forms.CheckboxSelectMultiple(attrs={"class": CHECK}))
    languages = forms.MultipleChoiceField(choices=list(LANGUAGES.items()), widget=forms.CheckboxSelectMultiple(attrs={"class": CHECK}))
    accept_notice = RegisterForm.base_fields["accept_notice"]
