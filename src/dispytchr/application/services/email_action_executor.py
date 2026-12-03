from collections.abc import Iterable, Mapping

from dispytchr.application.ports.outbound.action_dispatcher import ActionFailed
from dispytchr.application.ports.outbound.email_sender import EmailNotSent, EmailSender
from dispytchr.application.services.email_template import EmailTemplate
from dispytchr.domain.errors import InvalidSource
from dispytchr.domain.model.action import EmailAction
from dispytchr.domain.model.contact import Contact
from dispytchr.domain.model.source import Source


class EmailActionExecutor:
    """Runs email actions: renders the action's template and hands it to the `EmailSender`.

    Checks every action of `sources` when built, so a broken declaration stops the
    application from starting instead of failing on a visitor's request.
    """

    def __init__(
        self,
        sender: EmailSender,
        templates: Mapping[str, EmailTemplate],
        sources: Iterable[Source],
    ) -> None:
        for source in sources:
            for action in source.dispatch_policy.actions:
                if isinstance(action, EmailAction):
                    self._check(source, action, templates)
        self._sender = sender
        self._templates = dict(templates)

    def run(self, action: EmailAction, contact: Contact) -> None:
        email = self._templates[action.template].render(contact.email, action.parameters)
        try:
            self._sender.send(email)
        except EmailNotSent as error:
            raise ActionFailed(str(error)) from error

    @staticmethod
    def _check(source: Source, action: EmailAction, templates: Mapping[str, EmailTemplate]) -> None:
        where = f"source {source.id}, action {action.name}"
        template = templates.get(action.template)
        if template is None:
            raise InvalidSource(f"{where}: unknown template {action.template!r}")
        missing = sorted(template.placeholders - action.parameters.keys())
        if missing:
            raise InvalidSource(
                f"{where}: template {action.template!r} needs parameters: {', '.join(missing)}"
            )
