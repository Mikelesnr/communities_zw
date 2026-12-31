from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from core.forms import ContactForm, SignupForm
from core.models import Profile
from core.services.avatars import AvatarError, avatar_url, save_avatar
from core.services.verification import is_verified, send_verification, user_from_token


def register_view(request):
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        Profile.objects.create(user=user, phone_number=form.cleaned_data["phone"])
        login(request, user)
        send_verification(request, user)
        # Send invited people back to their invite, but never to another site.
        next_url = request.GET.get("next", "")
        if url_has_allowed_host_and_scheme(next_url, {request.get_host()}, request.is_secure()):
            return redirect(next_url)
        return redirect("chat")
    return render(request, "registration/register.html", {"form": form})


@login_required
def account_view(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    names = ("first_name", "last_name", "email")
    initial = {name: getattr(request.user, name) for name in names}
    initial["phone"] = profile.phone_number
    if request.method == "POST" and "upload" in request.POST:
        upload = request.FILES.get("avatar")
        try:
            if not upload:
                raise AvatarError("Choose a picture first.")
            save_avatar(profile, upload)
            messages.info(request, "Picture updated.")
        except AvatarError as exc:
            messages.info(request, str(exc))
        return redirect("account")
    form = ContactForm(request.POST or None, initial=initial, user=request.user)
    if request.method == "POST" and "resend" in request.POST:
        sent = send_verification(request, request.user)
        messages.info(request, "Check your inbox." if sent else "Please wait a minute and try again.")
        return redirect("account")
    if request.method == "POST" and form.is_valid():
        for name in names:
            setattr(request.user, name, form.cleaned_data[name])
        request.user.save(update_fields=names)
        profile.phone_number = form.cleaned_data["phone"]
        profile.save(update_fields=["phone_number", "updated_at"])
        if not is_verified(profile):
            send_verification(request, request.user)
        return redirect("account")
    return render(
        request,
        "registration/account.html",
        {"form": form, "verified": is_verified(profile), "avatar": avatar_url(profile)},
    )


def verify_email_view(request, token):
    # Confirmed by POST, so mail scanners that open links cannot verify an address.
    user = user_from_token(token)
    if user and request.method == "POST":
        profile, _ = Profile.objects.get_or_create(user=user)
        profile.verified_email = user.email
        profile.save(update_fields=["verified_email", "updated_at"])
        return redirect("chat" if request.user.is_authenticated else "login")
    return render(request, "registration/verify.html", {"valid": user is not None})
