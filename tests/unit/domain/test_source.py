from datetime import timedelta

import pytest

from dispytchr.domain.errors import DomainError, InvalidSource, UnknownSource
from dispytchr.domain.model.action import DispatchPolicy, EmailAction, NotificationAction
from dispytchr.domain.model.identifiers import SourceId
from dispytchr.domain.model.source import (
    DEFAULT_RATE_LIMIT,
    DeclaredSources,
    RateLimit,
    Source,
    SourceKind,
)

ORIGIN = "https://www.example.org"


def source(**overrides: object) -> Source:
    fields: dict[str, object] = {
        "id": SourceId("example-signup"),
        "kind": SourceKind.PUBLIC,
        "allowed_origins": (ORIGIN,),
        "consent_wording_version": "2026-11-v1",
    }
    return Source(**(fields | overrides))  # type: ignore[arg-type]


def test_source_defaults_to_5_requests_per_10_minutes() -> None:
    assert source().rate_limit == DEFAULT_RATE_LIMIT == RateLimit(5, 600)


def test_allows_only_declared_origins() -> None:
    declared = source()

    assert declared.allows_origin(ORIGIN)
    assert not declared.allows_origin("https://evil.example")
    assert not declared.allows_origin(None)


def test_extra_origins_are_merged_without_duplicates() -> None:
    extended = source().with_extra_origins(["http://localhost:8080", ORIGIN])

    assert extended.allowed_origins == (ORIGIN, "http://localhost:8080")
    assert extended.allows_origin("http://localhost:8080")


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"consent_wording_version": ""}, id="empty-wording-version"),
        pytest.param({"allowed_origins": ()}, id="public-without-origin"),
        pytest.param({"allowed_origins": ("example.org",)}, id="origin-without-scheme"),
        pytest.param({"allowed_origins": (ORIGIN + "/",)}, id="origin-with-trailing-slash"),
    ],
)
def test_invalid_source_is_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(InvalidSource):
        source(**overrides)


@pytest.mark.parametrize(("max_requests", "window_seconds"), [(0, 600), (5, 0), (-1, -1)])
def test_invalid_rate_limit_is_rejected(max_requests: int, window_seconds: int) -> None:
    with pytest.raises(InvalidSource):
        RateLimit(max_requests, window_seconds)


def email_action(name: str) -> EmailAction:
    return EmailAction(name=name, template="welcome", cooldown=timedelta(hours=1))


def test_source_declares_no_action_by_default() -> None:
    assert source().dispatch_policy == DispatchPolicy()


def test_dispatch_policy_lists_the_declared_actions_in_order() -> None:
    actions = (email_action("send-welcome"), email_action("notify"))

    assert source(actions=actions).dispatch_policy.actions == actions


def test_source_with_duplicate_action_names_is_rejected_and_named() -> None:
    with pytest.raises(InvalidSource, match=r"example-signup.*send-welcome"):
        source(actions=(email_action("send-welcome"), email_action("send-welcome")))


def test_unknown_source_is_a_domain_error_naming_the_source() -> None:
    error = UnknownSource("nope")

    assert isinstance(error, DomainError)
    assert error.source_id == "nope"
    assert "'nope'" in str(error)


# Declared sources, checked as a whole


def test_declared_sources_keep_their_order() -> None:
    first, second = source(), source(id=SourceId("event-2026"))

    assert DeclaredSources((first, second)).sources == (first, second)


def test_no_source_is_allowed() -> None:
    assert DeclaredSources().sources == ()


def test_duplicate_source_identifiers_are_rejected_and_named() -> None:
    with pytest.raises(InvalidSource, match="duplicate source identifiers: example-signup"):
        DeclaredSources((source(), source(id=SourceId("event-2026")), source()))


def test_action_name_shared_by_two_sources_is_rejected_and_named() -> None:
    signup = source(actions=(email_action("send-welcome"),))
    event = source(id=SourceId("event-2026"), actions=(email_action("send-welcome"),))

    with pytest.raises(InvalidSource, match="several sources: send-welcome"):
        DeclaredSources((signup, event))


def test_notification_name_shared_by_two_sources_is_rejected_and_named() -> None:
    signup = source(actions=(NotificationAction("notify-team"),))
    event = source(id=SourceId("event-2026"), actions=(NotificationAction("notify-team"),))

    with pytest.raises(InvalidSource, match="several sources: notify-team"):
        DeclaredSources((signup, event))


def test_sources_with_distinct_action_names_are_accepted() -> None:
    signup = source(actions=(email_action("send-welcome"),))
    event = source(id=SourceId("event-2026"), actions=(email_action("send-ticket"),))

    assert len(DeclaredSources((signup, event)).sources) == 2
