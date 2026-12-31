"""A Django email backend that sends through the Gmail API over HTTPS."""

import base64
import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

TOKEN_URL = "https://oauth2.googleapis.com/token"
SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"

logger = logging.getLogger(__name__)


def _post(url: str, data: bytes, headers: dict) -> dict:
    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        # Google explains the failure in the body; urllib's message leaves it out.
        detail = exc.read().decode(errors="replace")
        raise RuntimeError(f"Google returned {exc.code} for {url}: {detail}") from exc


def _access_token() -> str:
    """Swap the long-lived refresh token for a short-lived access token."""
    form = urllib.parse.urlencode(
        {
            "client_id": settings.GMAIL_CLIENT_ID,
            "client_secret": settings.GMAIL_CLIENT_SECRET,
            "refresh_token": settings.GMAIL_REFRESH_TOKEN,
            "grant_type": "refresh_token",
        }
    ).encode()
    return _post(TOKEN_URL, form, {})["access_token"]


class GmailBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        token = _access_token()
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        for message in email_messages:
            raw = base64.urlsafe_b64encode(message.message().as_bytes()).decode()
            _post(SEND_URL, json.dumps({"raw": raw}).encode(), headers)
        return len(email_messages)
