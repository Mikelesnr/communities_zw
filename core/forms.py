from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User
from django.core.validators import RegexValidator

phone_validator = RegexValidator(r"^\+?[0-9 ]{7,20}$", "Enter a valid phone number.")


class ContactForm(forms.Form):
    """Private contact details, never shown unless their owner shares them."""

    email = forms.EmailField(help_text="Used to sign in. Private unless you share it.")
    phone = forms.CharField(required=False, max_length=20, validators=[phone_validator],
                            help_text="Optional. Private unless you share it.")

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        others = User.objects.filter(email__iexact=email)
        if self.user:
            others = others.exclude(pk=self.user.pk)
        if others.exists():
            raise forms.ValidationError("An account with that email already exists.")
        return email


class SignupForm(UserCreationForm):
    email = forms.EmailField(help_text="Used to sign in. Private unless you share it.")
    phone = forms.CharField(required=False, max_length=20, validators=[phone_validator],
                            help_text="Optional. Private unless you share it.")

    field_order = ["username", "email", "phone", "password1", "password2"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Nickname"
        self.fields["username"].help_text = "This is what other people see."

    def clean_username(self):
        name = super().clean_username()
        if "@" in name:
            raise forms.ValidationError("A nickname cannot contain @.")
        return name

    def clean_email(self):
        return ContactForm.clean_email(self)

    user = None

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        if commit:
            user.save()
        return user


class EmailLoginForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Email"

    def clean_username(self):
        value = self.cleaned_data["username"].strip()
        # Accounts made before this change (and superusers) can still use their nickname.
        if "@" in value:
            match = User.objects.filter(email__iexact=value).order_by("pk").first()
            if match:
                return match.username
        return value
