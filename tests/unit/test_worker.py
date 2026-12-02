from collections.abc import Callable, Sequence

import pytest

from dispytchr import worker
from dispytchr.adapters.outbound.email.templates import EXAMPLE_TEMPLATES_DIR
from dispytchr.application.ports.inbound.run_pending_actions import RunPendingActionsPort
from dispytchr.application.use_cases.run_pending_actions import RunPendingActions


def test_entry_point_hands_the_wired_use_case_to_the_worker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Neither the engine nor the SMTP sender connects until first used.
    monkeypatch.setenv("DISPYTCHR_DATABASE_URL", "postgresql+psycopg://u:p@localhost:5432/d")
    monkeypatch.setenv("DISPYTCHR_SMTP_HOST", "localhost")
    monkeypatch.setenv("DISPYTCHR_SMTP_FROM", "hello@sender.example")
    monkeypatch.setenv("DISPYTCHR_SOURCES_MODULE", "dispytchr.sources")
    monkeypatch.setenv("DISPYTCHR_TEMPLATES_DIR", str(EXAMPLE_TEMPLATES_DIR))
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    built: list[RunPendingActionsPort] = []

    def fake_run_worker(
        build_actions: Callable[[], RunPendingActionsPort], argv: Sequence[str] | None = None
    ) -> None:
        built.append(build_actions())

    monkeypatch.setattr(worker, "run_worker", fake_run_worker)

    worker.main()

    [actions] = built
    assert isinstance(actions, RunPendingActions)
