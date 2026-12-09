"""Example request sources, served by `make dev`.

Copy this module outside dispytchr, declare your own sources in it, and point
`DISPYTCHR_SOURCES_MODULE` to it (any importable module with a `SOURCES` tuple).
Configuration as code: checked by mypy, validated by the value objects when the module
is imported, then by `DeclaredSources` (duplicate ids, shared action names) and
`EmailActionExecutor` (templates and their parameters) when the application starts.
Environment-specific origins come from `DISPYTCHR_EXTRA_ALLOWED_ORIGINS`, not from here.
A source called from a backend instead of a page is of kind `server` and declares the
SHA-256 of its key (`key_sha256`) instead of origins; see the README.
When the wording of a consent checkbox changes, bump its `consent_wording_version`.
"""

from datetime import timedelta

from dispytchr.domain.model.action import EmailAction
from dispytchr.domain.model.identifiers import SourceId
from dispytchr.domain.model.source import RateLimit, Source, SourceKind

SOURCES: tuple[Source, ...] = (
    Source(
        id=SourceId("example-signup"),
        kind=SourceKind.PUBLIC,
        allowed_origins=("https://www.example.org",),
        consent_wording_version="v1",
        rate_limit=RateLimit(max_requests=5, window_seconds=600),
        actions=(
            EmailAction(
                name="send-welcome",
                template="welcome",
                cooldown=timedelta(hours=1),
                parameters={"link_url": "https://www.example.org/welcome"},
            ),
        ),
    ),
    Source(
        id=SourceId("my-app"),
        kind=SourceKind.SERVER,
        key_sha256="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        consent_wording_version="v1",
        rate_limit=RateLimit(max_requests=100, window_seconds=600),
    ),
)
