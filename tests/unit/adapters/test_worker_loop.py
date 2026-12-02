import logging
import os
import signal
from collections.abc import Callable, Iterator

import pytest

from dispytchr.adapters.inbound.worker import Worker, run_worker
from dispytchr.adapters.inbound.worker.loop import STOP_SIGNALS


class ScriptedActions:
    """Answers `run_next` from a script; calls `on_run` before each answer."""

    def __init__(self, *answers: bool) -> None:
        self.answers = list(answers)
        self.calls = 0
        self.on_run: Callable[[], object] = lambda: None

    def run_next(self) -> bool:
        self.calls += 1
        self.on_run()
        return self.answers.pop(0) if self.answers else False


@pytest.fixture(autouse=True)
def restore_signal_handlers() -> Iterator[None]:
    saved = {signum: signal.getsignal(signum) for signum in STOP_SIGNALS}
    yield
    for signum, handler in saved.items():
        signal.signal(signum, handler)


def test_run_once_drains_the_due_actions() -> None:
    actions = ScriptedActions(True, True, True)

    assert Worker(actions).run_once() == 3
    assert actions.calls == 4


def test_run_once_with_nothing_due() -> None:
    assert Worker(ScriptedActions()).run_once() == 0


class DatabaseDown(Exception):
    pass


def failing_once(actions: ScriptedActions) -> None:
    if actions.calls == 1:
        raise DatabaseDown("contact alice@example.com rejected")


def test_unexpected_error_is_logged_without_its_message(caplog: pytest.LogCaptureFixture) -> None:
    actions = ScriptedActions(True, True)
    actions.on_run = lambda: failing_once(actions)

    assert Worker(actions).run_once() == 0

    [record] = caplog.records
    assert (record.getMessage(), getattr(record, "exception.type")) == (
        "unhandled error",
        "DatabaseDown",
    )
    assert "alice@example.com" not in caplog.text


def test_worker_keeps_running_after_an_unexpected_error() -> None:
    actions = ScriptedActions(True, True, False)
    worker = Worker(actions, poll_interval=0)

    def fail_first_then_stop() -> None:
        if actions.calls == 4:
            worker.stop()
        failing_once(actions)

    actions.on_run = fail_first_then_stop
    worker.run_forever()

    assert actions.calls == 4
    assert actions.answers == []


def test_run_forever_waits_when_idle_and_tries_again() -> None:
    actions = ScriptedActions(True, False, True, False)
    worker = Worker(actions, poll_interval=0)

    def stop_after_four_calls() -> None:
        if actions.calls == 4:
            worker.stop()

    actions.on_run = stop_after_four_calls
    worker.run_forever()

    assert actions.calls == 4


@pytest.mark.parametrize("signum", STOP_SIGNALS)
def test_stop_signal_finishes_the_action_in_progress(signum: signal.Signals) -> None:
    actions = ScriptedActions(True, True, True)
    worker = Worker(actions)
    worker.stop_on_signals()
    # The signal arrives while the first action is being tried.
    actions.on_run = lambda: os.kill(os.getpid(), signum) if actions.calls == 1 else None

    assert worker.run_once() == 1
    assert actions.calls == 1


def test_stop_signal_ends_the_idle_wait() -> None:
    actions = ScriptedActions()
    worker = Worker(actions, poll_interval=60)
    worker.stop_on_signals()
    actions.on_run = lambda: os.kill(os.getpid(), signal.SIGTERM)

    worker.run_forever()

    assert actions.calls == 1


def test_command_once_runs_the_due_actions_and_exits(caplog: pytest.LogCaptureFixture) -> None:
    actions = ScriptedActions(True, True)
    caplog.set_level(logging.INFO)

    run_worker(lambda: actions, ["--once"])

    assert actions.calls == 3
    assert [(r.message, getattr(r, "actions_tried", None)) for r in caplog.records] == [
        ("worker started", None),
        ("worker finished", 2),
    ]


def test_command_loops_until_a_stop_signal(caplog: pytest.LogCaptureFixture) -> None:
    actions = ScriptedActions(True)
    actions.on_run = lambda: os.kill(os.getpid(), signal.SIGTERM) if actions.calls == 2 else None
    caplog.set_level(logging.INFO)

    run_worker(lambda: actions, [])

    assert actions.calls == 2
    assert [(r.message, getattr(r, "mode", None)) for r in caplog.records] == [
        ("worker started", "loop"),
        ("worker stopped", None),
    ]


@pytest.mark.parametrize("argv", [["--help"], ["--forever"]])
def test_command_reads_its_options_before_building_the_application(argv: list[str]) -> None:
    def build() -> ScriptedActions:
        raise AssertionError("the application must not be built")

    with pytest.raises(SystemExit):
        run_worker(build, argv)
