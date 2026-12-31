"""Create Google Meet links with the caller's own account.

The access token is used once and thrown away, so no Google tokens are stored.
"""

import json
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SPACES_URL = "https://meet.googleapis.com/v2/spaces"
SCOPE = "https://www.googleapis.com/auth/meetings.space.created"


class MeetError(Exception):
    pass


def consent_url(redirect_uri: str, state: str) -> str:
    query = urllib.parse.urlencode(
        {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": SCOPE,
            "state": state,
        }
    )
    return f"{AUTH_URL}?{query}"


def _post(url: str, data: bytes, headers: dict) -> dict:
    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")
        raise MeetError(f"Google returned {exc.code} for {url}: {detail}") from exc
    except (OSError, ValueError) as exc:
        raise MeetError(f"Could not reach Google: {exc}") from exc


def create_meeting(code: str, redirect_uri: str) -> str:
    form = urllib.parse.urlencode(
        {
            "code": code,
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
    ).encode()
    token = _post(TOKEN_URL, form, {})["access_token"]
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    return _post(SPACES_URL, b"{}", headers)["meetingUri"]
