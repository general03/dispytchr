import argparse
import logging
import signal
import threading
from collections.abc import Callable, Sequence

from dispytchr.adapters.inbound.error_log import log_unhandled_error
from dispytchr.application.ports.inbound.run_pending_actions import RunPendingActionsPort

POLL_INTERVAL_SECONDS = 2.0
STOP_SIGNALS = (signal.SIGTERM, signal.SIGINT)

_logger = logging.getLogger(__name__)


class Worker:
    """Runs due actions one at a time until stopped, and waits when none is due.

    An unexpected error (database down, a bug) is logged and handled like "nothing due":
    the worker waits, then tries again, so one bad moment does not stop the sending. The
    action it was running stays leased, and is tried again once its lease ends.
    """

    def __init__(
        self, actions: RunPendingActionsPort, poll_interval: float = POLL_INTERVAL_SECONDS
    ) -> None:
        self._actions = actions
        self._poll_interval = poll_interval
        self._stopping = threading.Event()

    def run_once(self) -> int:
        """Run every due action, then return how many were tried."""
        tried = 0
        while not self._stopping.is_set() and self._run_next():
            tried += 1
        return tried

    def run_forever(self) -> None:
        while not self._stopping.is_set():
            if not self._run_next():
                self._stopping.wait(self._poll_interval)

    def _run_next(self) -> bool:
        try:
            return self._actions.run_next()
        except Exception as error:
            # Not raised again: Python would print it with its message.
            log_unhandled_error(error)
            return False

    def stop(self) -> None:
        """Stop after the action in progress, if any."""
        self._stopping.set()

    def stop_on_signals(self) -> None:
        # The handler only sets a flag, so the email being sent is not cut off.
        for signum in STOP_SIGNALS:
            signal.signal(signum, lambda _signum, _frame: self.stop())


def run_worker(
    build_actions: Callable[[], RunPendingActionsPort], argv: Sequence[str] | None = None
) -> None:
    """Command line of `dispytchr-worker`.

    The options are read before `build_actions` runs, so `--help` needs no configuration.
    """
    parser = argparse.ArgumentParser(
        prog="dispytchr-worker", description="Run the queued actions of the captured requests."
    )
    parser.add_argument(
        "--once", action="store_true", help="run the due actions, then exit (for a scheduler)"
    )
    once = parser.parse_args(argv).once
    worker = Worker(build_actions())
    worker.stop_on_signals()
    _logger.info("worker started", extra={"mode": "once" if once else "loop"})
    if once:
        _logger.info("worker finished", extra={"actions_tried": worker.run_once()})
    else:
        worker.run_forever()
        _logger.info("worker stopped")
