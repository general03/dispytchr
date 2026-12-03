from typing import Protocol


class NotificationNotSent(Exception):
    """The team's chat service did not accept the message.

    The message is a short summary that is safe to store, such as `notification timeout`.
    It never holds the destination, which is a secret.
    """


class TeamNotifier(Protocol):
    def notify(self, text: str) -> None:
        """Post `text` to the team's channel. Raises `NotificationNotSent` if not accepted."""
        ...
