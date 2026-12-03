from collections.abc import Iterable

from dispytchr.application.ports.outbound.action_dispatcher import ActionFailed
from dispytchr.application.ports.outbound.team_notifier import NotificationNotSent, TeamNotifier
from dispytchr.domain.errors import InvalidSource
from dispytchr.domain.model.action import NotificationAction
from dispytchr.domain.model.contact import ConsentPurpose, Contact
from dispytchr.domain.model.customer_request import CustomerRequest
from dispytchr.domain.model.source import Source

NO_DESTINATION = "no notification destination is configured"


class NotificationActionExecutor:
    """Runs notification actions: tells the team that a request was captured.

    The message names the source and the newsletter consent of the request, never the
    contact. Built without a `notifier` when none is configured, it stops the application
    from starting if a source declares a notification action.
    """

    def __init__(self, notifier: TeamNotifier | None, sources: Iterable[Source]) -> None:
        if notifier is None:
            for source in sources:
                for action in source.dispatch_policy.actions:
                    if isinstance(action, NotificationAction):
                        raise InvalidSource(
                            f"source {source.id}, action {action.name}: {NO_DESTINATION}"
                        )
        self._notifier = notifier

    def run(self, request: CustomerRequest, contact: Contact) -> None:
        if self._notifier is None:
            raise ActionFailed(NO_DESTINATION)
        try:
            self._notifier.notify(self._message(request, contact))
        except NotificationNotSent as error:
            raise ActionFailed(str(error)) from error

    @staticmethod
    def _message(request: CustomerRequest, contact: Contact) -> str:
        consented = contact.consented_through(ConsentPurpose.NEWSLETTER, request.id)
        return (
            f"New request on {request.source_id.value} (newsletter: {'yes' if consented else 'no'})"
        )
