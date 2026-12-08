import dataclasses
import hashlib
import hmac
import re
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
    SERVER = "server"
    """Called from an application's backend, which proves itself with a secret key."""


_KEY_SHA256 = re.compile(r"[0-9a-f]{64}")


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


@dataclass(frozen=True, slots=True, kw_only=True)
class Source:
    """A declared origin of customer requests.

    A `public` source lists the page origins allowed to call it. A `server` source
    declares instead the SHA-256 of the key its backend sends: the key itself stays with
    the backend, so the sources module can be committed.
    """

    id: SourceId
    kind: SourceKind
    consent_wording_version: str
    allowed_origins: tuple[str, ...] = ()
    key_sha256: str = field(default="", repr=False)
    rate_limit: RateLimit = field(default=DEFAULT_RATE_LIMIT)
    actions: tuple[Action, ...] = ()

    def __post_init__(self) -> None:
        try:
            DispatchPolicy(self.actions)
        except InvalidAction as error:
            raise InvalidSource(f"source {self.id}: {error}") from error
        if not self.consent_wording_version:
            raise InvalidSource(f"source {self.id}: consent_wording_version must not be empty")
        match self.kind:
            case SourceKind.PUBLIC:
                self._check_public()
            case SourceKind.SERVER:
                self._check_server()
            case _:
                # The sources module is plain Python: mypy may not have checked it.
                raise InvalidSource(f"source {self.id}: unknown kind {self.kind!r}")

    def _check_public(self) -> None:
        if self.key_sha256:
            raise InvalidSource(f"source {self.id}: a public source has no key")
        if not self.allowed_origins:
            raise InvalidSource(f"source {self.id}: a public source needs allowed origins")
        for origin in self.allowed_origins:
            if not origin or origin.endswith("/") or "://" not in origin:
                raise InvalidSource(
                    f"source {self.id}: invalid origin {origin!r}, "
                    "expected scheme://host[:port] without trailing slash"
                )

    def _check_server(self) -> None:
        if self.allowed_origins:
            raise InvalidSource(f"source {self.id}: a server source has no allowed origins")
        if not _KEY_SHA256.fullmatch(self.key_sha256):
            raise InvalidSource(
                f"source {self.id}: key_sha256 must be 64 lowercase hexadecimal characters"
            )

    @property
    def dispatch_policy(self) -> DispatchPolicy:
        return DispatchPolicy(self.actions)

    def allows_origin(self, origin: str | None) -> bool:
        return origin is not None and origin in self.allowed_origins

    def accepts_key(self, key: str | None) -> bool:
        if self.kind != SourceKind.SERVER or not key:
            return False
        presented = hashlib.sha256(key.encode()).hexdigest()
        return hmac.compare_digest(presented, self.key_sha256)

    def with_extra_origins(self, origins: Iterable[str]) -> Self:
        """Add the environment's origins; a server source is never called from a page."""
        if self.kind == SourceKind.SERVER:
            return self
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
