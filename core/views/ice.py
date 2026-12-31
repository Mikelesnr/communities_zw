import logging

from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from core.services.ice import ice_config

logger = logging.getLogger(__name__)


@login_required
@require_GET
def ice_servers(request):
    # A modest cap, so one account cannot run up the TURN allowance with credentials.
    key = f"ice:{request.user.pk}"
    cache.add(key, 0, 3600)
    if cache.incr(key) > 30:
        return JsonResponse({"error": "Too many transfers. Try again later."}, status=429)
    try:
        return JsonResponse(ice_config())
    except (OSError, ValueError, KeyError):
        logger.exception("Could not get TURN credentials")
        return JsonResponse({"error": "File transfer is unavailable right now."}, status=502)
