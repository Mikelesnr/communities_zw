from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.validators import RegexValidator

MAX_LOGIN_FAILURES = 5
LOCKOUT_SECONDS = 15 * 60
phone_validator = RegexValidator(r"^\+?[0-9 ]{7,20}$", "Enter a valid phone number.")


class ContactForm(forms.Form):
    """Private contact details, never shown unless their owner shares them."""

    first_name = forms.CharField(max_length=150, help_text="Not shown to other members.")
    last_name = forms.CharField(max_length=150)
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
    first_name = forms.CharField(max_length=150, help_text="Not shown to other members.")
    last_name = forms.CharField(max_length=150)
    email = forms.EmailField(help_text="Used to sign in. Private unless you share it.")
    phone = forms.CharField(required=False, max_length=20, validators=[phone_validator],
                            help_text="Optional. Private unless you share it.")

    field_order = ["first_name", "last_name", "username", "email", "phone", "password1", "password2"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Username"
        self.fields["username"].help_text = "Shown to other people in chat."

    def clean_username(self):
        name = super().clean_username()
        if "@" in name:
            raise forms.ValidationError("A username cannot contain @.")
        return name

    def clean_email(self):
        return ContactForm.clean_email(self)

    user = None

    def save(self, commit=True):
        user = super().save(commit=False)
        for field in ("first_name", "last_name", "email"):
            setattr(user, field, self.cleaned_data[field])
        if commit:
            user.save()
        return user


class EmailLoginForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Email"

    def clean(self):
        ip = self.request.META.get("REMOTE_ADDR", "") if self.request else ""
        key = f"login-fail:{ip}:{self.cleaned_data.get('username', '').lower()}"
        if cache.get(key, 0) >= MAX_LOGIN_FAILURES:
            raise forms.ValidationError("Too many attempts. Try again in 15 minutes.")
        try:
            cleaned = super().clean()
        except forms.ValidationError:
            cache.add(key, 0, LOCKOUT_SECONDS)
            cache.incr(key)
            raise
        cache.delete(key)
        return cleaned

    def clean_username(self):
        value = self.cleaned_data["username"].strip()
        # Accounts made before this change (and superusers) can still use their nickname.
        if "@" in value:
            match = User.objects.filter(email__iexact=value).order_by("pk").first()
            if match:
                return match.username
        return value
