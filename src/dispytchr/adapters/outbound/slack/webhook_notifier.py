import json
import urllib.request
from http.client import HTTPException
from urllib.error import HTTPError, URLError

from dispytchr.application.ports.outbound.team_notifier import NotificationNotSent

NOTIFICATION_TIMEOUT_SECONDS = 10.0


class SlackWebhookNotifier:
    """Posts plain-text messages to a Slack incoming webhook.

    The webhook URL lets anyone post in the channel: it never appears in `repr`, in an
    error summary or in a log.
    """

    def __init__(self, url: str, timeout: float = NOTIFICATION_TIMEOUT_SECONDS) -> None:
        self._url = url
        self._timeout = timeout

    def __repr__(self) -> str:
        return f"{type(self).__name__}(timeout={self._timeout})"

    def notify(self, text: str) -> None:
        request = urllib.request.Request(
            self._url,
            data=json.dumps({"text": text}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout):
                pass
        except HTTPError as error:
            raise NotificationNotSent(f"notification refused: http {error.code}") from None
        except (OSError, HTTPException) as error:  # HTTPException: a malformed answer
            raise NotificationNotSent(self._summary(error)) from None

    @staticmethod
    def _summary(error: OSError | HTTPException) -> str:
        reason = error.reason if isinstance(error, URLError) else error
        if isinstance(reason, TimeoutError):
            return "notification timeout"
        return "notification unreachable"
