import logging
from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def restore_dispytchr_logger() -> Iterator[None]:
    """`bootstrap()` configures the process-wide `dispytchr` logger: undo it after each test."""
    logger = logging.getLogger("dispytchr")
    handlers, level, propagate = list(logger.handlers), logger.level, logger.propagate
    yield
    logger.handlers[:] = handlers
    logger.setLevel(level)
    logger.propagate = propagate
