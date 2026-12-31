"""Connection servers for direct (WebRTC) file transfers."""

import json
import logging
import urllib.request

from django.conf import settings

STUN_ONLY = [{"urls": ["stun:stun.cloudflare.com:3478"]}]

logger = logging.getLogger(__name__)


def ice_config() -> dict:
    """Relay through TURN when configured (hides IP addresses), otherwise STUN only."""
    if not (settings.TURN_KEY_ID and settings.TURN_KEY_API_TOKEN):
        return {"iceServers": STUN_ONLY, "relay": False}
    request = urllib.request.Request(
        f"https://rtc.live.cloudflare.com/v1/turn/keys/{settings.TURN_KEY_ID}"
        "/credentials/generate-ice-servers",
        data=json.dumps({"ttl": 3600}).encode(),
        headers={
            "Authorization": f"Bearer {settings.TURN_KEY_API_TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "communities-zw",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        servers = json.load(response)["iceServers"]
    for server in servers:
        # Browsers block port 53, which only slows the connection down.
        server["urls"] = [u for u in server["urls"] if not u.split("?")[0].endswith(":53")]
    return {"iceServers": servers, "relay": True}
