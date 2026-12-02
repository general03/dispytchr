"""Worker process: runs the queued actions outside the HTTP requests."""

from dispytchr.adapters.inbound.worker.loop import Worker, run_worker

__all__ = ["Worker", "run_worker"]
