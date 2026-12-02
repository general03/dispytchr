"""Composition root of the `dispytchr-worker` process."""

from dispytchr.adapters.inbound.worker import run_worker
from dispytchr.bootstrap import bootstrap


def main() -> None:
    run_worker(lambda: bootstrap().use_cases.run_pending_actions)
