from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from core.forms import ContactForm, SignupForm
from core.models import Profile


def register_view(request):
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        Profile.objects.create(user=user, phone_number=form.cleaned_data["phone"])
        login(request, user)
        # Send invited people back to their invite, but never to another site.
        next_url = request.GET.get("next", "")
        if url_has_allowed_host_and_scheme(next_url, {request.get_host()}, request.is_secure()):
            return redirect(next_url)
        return redirect("chat")
    return render(request, "registration/register.html", {"form": form})


@login_required
def account_view(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    initial = {"email": request.user.email, "phone": profile.phone_number}
    form = ContactForm(request.POST or None, initial=initial, user=request.user)
    if request.method == "POST" and form.is_valid():
        request.user.email = form.cleaned_data["email"]
        request.user.save(update_fields=["email"])
        profile.phone_number = form.cleaned_data["phone"]
        profile.save(update_fields=["phone_number", "updated_at"])
        return redirect("chat")
    return render(request, "registration/account.html", {"form": form})
