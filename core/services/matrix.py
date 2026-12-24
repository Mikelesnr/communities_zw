import json
import logging
import urllib.error
import urllib.request
import uuid
from django.conf import settings

logger = logging.getLogger(__name__)


class MatrixDispatchError(RuntimeError):
    pass


class MatrixClient:
    """
    Matrix dispatch adapter for communities_zw.

    Runs as a no-op logger while MATRIX_BOT_ACCESS_TOKEN is unset so local
    development and Supabase migrations stay unblocked.
    """

    def __init__(
        self,
        *,
        base_url: str | None = None,
        access_token: str | None = None,
        timeout_seconds: float = 5.0,
    ) -> None:
        raw_url = (
            base_url
            if base_url is not None
            else getattr(settings, "MATRIX_HOMESERVER_URL", "")
        )
        self.base_url = raw_url.rstrip("/")
        self.access_token = (
            access_token
            if access_token is not None
            else getattr(settings, "MATRIX_BOT_ACCESS_TOKEN", "")
        )
        self.timeout_seconds = timeout_seconds

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url and self.access_token)

    def send_panic_alert(
        self,
        room_id: str | None,
        message: str,
        *,
        txn_id: str | None = None,
    ) -> bool:
        if not self.is_configured or not room_id:
            logger.info(
                "Matrix dispatch skipped (configured=%s, room_id=%s): %s",
                self.is_configured,
                room_id,
                message,
            )
            return False

        transaction_id = txn_id or str(uuid.uuid4())
        url = (
            f"{self.base_url}/_matrix/client/v3/rooms/"
            f"{urllib.parse.quote(room_id, safe='')}/send/m.room.message/{transaction_id}"
        )
        payload = json.dumps({"msgtype": "m.text", "body": message}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            method="PUT",
            headers={
                "Authorization": f"Bearer {self.access_token}",
                "Content-Type": "application/json",
            },
        )

        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                return 200 <= resp.status < 300
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            logger.warning("Matrix HTTP %s sending alert to %s: %s", exc.code, room_id, body)
            return False
        except urllib.error.URLError as exc:
            logger.warning("Matrix network error sending alert to %s: %s", room_id, exc.reason)
            return False
