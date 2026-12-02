from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from types import MappingProxyType

from dispytchr.domain.errors import InvalidAction
from dispytchr.domain.model.duplicates import duplicates


@dataclass(frozen=True, slots=True)
class EmailAction:
    """Send an email built from `template` and `parameters` to the contact of a request.

    A contact who received this email successfully less than `cooldown` ago is not sent it
    again.
    """

    name: str
    template: str
    cooldown: timedelta
    parameters: Mapping[str, str] = field(default_factory=dict, hash=False)

    def __post_init__(self) -> None:
        if not self.name:
            raise InvalidAction("action name must not be empty")
        if not self.template:
            raise InvalidAction(f"action {self.name}: template must not be empty")
        if self.cooldown <= timedelta(0):
            raise InvalidAction(f"action {self.name}: cooldown must be positive")
        object.__setattr__(self, "parameters", MappingProxyType(dict(self.parameters)))


type Action = EmailAction


@dataclass(frozen=True, slots=True)
class DispatchPolicy:
    """The actions to run after a request is captured, in the order they run."""

    actions: tuple[Action, ...] = ()

    def __post_init__(self) -> None:
        # Attempts are looked up by action name, so a name must be unique within a source.
        names = duplicates(a.name for a in self.actions)
        if names:
            raise InvalidAction(f"duplicate action names: {', '.join(names)}")

    def action_named(self, name: str) -> Action | None:
        return next((action for action in self.actions if action.name == name), None)
