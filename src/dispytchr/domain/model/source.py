import dataclasses
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Self

from dispytchr.domain.errors import InvalidAction, InvalidSource
from dispytchr.domain.model.action import Action, DispatchPolicy
from dispytchr.domain.model.duplicates import duplicates
from dispytchr.domain.model.identifiers import SourceId


class SourceKind(StrEnum):
    PUBLIC = "public"
    """Called from a browser: no secret, protected by origin, rate limit and honeypot."""


@dataclass(frozen=True, slots=True)
class RateLimit:
    """At most `max_requests` submissions per client over a sliding `window_seconds`."""

    max_requests: int
    window_seconds: int

    def __post_init__(self) -> None:
        if self.max_requests < 1:
            raise InvalidSource(f"rate limit max_requests must be >= 1, got {self.max_requests}")
        if self.window_seconds < 1:
            raise InvalidSource(
                f"rate limit window_seconds must be >= 1, got {self.window_seconds}"
            )


DEFAULT_RATE_LIMIT = RateLimit(max_requests=5, window_seconds=600)


@dataclass(frozen=True, slots=True)
class Source:
    """A declared origin of customer requests."""

    id: SourceId
    kind: SourceKind
    allowed_origins: tuple[str, ...]
    consent_wording_version: str
    rate_limit: RateLimit = field(default=DEFAULT_RATE_LIMIT)
    actions: tuple[Action, ...] = ()

    def __post_init__(self) -> None:
        try:
            DispatchPolicy(self.actions)
        except InvalidAction as error:
            raise InvalidSource(f"source {self.id}: {error}") from error
        if not self.consent_wording_version:
            raise InvalidSource(f"source {self.id}: consent_wording_version must not be empty")
        if not self.allowed_origins:
            raise InvalidSource(f"source {self.id}: a source needs allowed origins")
        for origin in self.allowed_origins:
            if not origin or origin.endswith("/") or "://" not in origin:
                raise InvalidSource(
                    f"source {self.id}: invalid origin {origin!r}, "
                    "expected scheme://host[:port] without trailing slash"
                )

    @property
    def dispatch_policy(self) -> DispatchPolicy:
        return DispatchPolicy(self.actions)

    def allows_origin(self, origin: str | None) -> bool:
        return origin is not None and origin in self.allowed_origins

    def with_extra_origins(self, origins: Iterable[str]) -> Self:
        merged = tuple(dict.fromkeys((*self.allowed_origins, *origins)))
        return dataclasses.replace(self, allowed_origins=merged)


@dataclass(frozen=True, slots=True)
class DeclaredSources:
    """All the sources served together, checked as a whole."""

    sources: tuple[Source, ...] = ()

    def __post_init__(self) -> None:
        ids = duplicates(source.id.value for source in self.sources)
        if ids:
            raise InvalidSource(f"duplicate source identifiers: {', '.join(ids)}")
        # The cooldown looks up past attempts by action name over all requests of a
        # contact, whatever their source: two sources must not share an action name.
        names = duplicates(
            action.name for source in self.sources for action in source.dispatch_policy.actions
        )
        if names:
            raise InvalidSource(f"action names declared by several sources: {', '.join(names)}")
