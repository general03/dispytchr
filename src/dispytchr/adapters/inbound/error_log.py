"""Logging of the unexpected errors that reach an inbound adapter."""

import logging
import traceback

_logger = logging.getLogger(__name__)


def log_unhandled_error(error: Exception) -> None:
    """Log an unexpected error with its type and frames, never its message.

    The message can quote stored data, such as a database error that repeats an email.
    """
    _logger.error(
        "unhandled error",
        extra={
            "exception.type": type(error).__name__,
            "exception.stacktrace": "".join(traceback.format_tb(error.__traceback__)),
        },
    )
