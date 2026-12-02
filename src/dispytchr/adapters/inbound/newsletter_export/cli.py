import argparse
import logging
import sys
from collections.abc import Callable, Sequence
from datetime import date

from dispytchr.adapters.inbound.error_log import log_unhandled_error
from dispytchr.application.ports.inbound.newsletter_export import (
    ExportNewsletterContactsPort,
    ExportPeriod,
)
from dispytchr.application.ports.outbound.email_sender import EmailNotSent
from dispytchr.domain.errors import InvalidEmail
from dispytchr.domain.model.email import Email

MAX_LAST_DAYS = 36_500
"""About a century: more would not fit in a date."""

_logger = logging.getLogger(__name__)


def export_newsletter(
    build_export: Callable[[], ExportNewsletterContactsPort], argv: Sequence[str] | None = None
) -> None:
    """Command line of `dispytchr-export-newsletter`.

    The options are read before `build_export` runs, so a wrong option needs no
    configuration and reads no data.
    """
    options = _parser().parse_args(argv)
    period = ExportPeriod(since_day=options.since, last_days=options.last_days)
    export = build_export()
    try:
        file = export.execute(period, send_to=options.send_to)
        if options.send_to is None:
            # Fully built before the first byte is written, so a failure leaves no half file.
            sys.stdout.buffer.write(file.content)
            sys.stdout.buffer.flush()
    except EmailNotSent as error:
        # The summary is fixed text such as `smtp timeout`: it never holds an address.
        raise SystemExit(f"newsletter export not sent: {error}") from None
    except Exception as error:
        # Not raised again: Python would print it with its message, which can quote an email.
        log_unhandled_error(error)
        raise SystemExit(1) from None
    _logger.info(
        "newsletter exported", extra={"count": file.count, "sent": options.send_to is not None}
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dispytchr-export-newsletter",
        description="List, as CSV, the contacts with an active newsletter consent.",
    )
    period = parser.add_mutually_exclusive_group()
    period.add_argument(
        "--since",
        type=_day,
        metavar="YYYY-MM-DD",
        help="consents granted or renewed on or after this day (UTC)",
    )
    period.add_argument(
        "--last-days",
        type=_days,
        metavar="N",
        help="consents granted or renewed in the last N days (for a scheduled run)",
    )
    parser.add_argument(
        "--send-to",
        type=_recipient,
        metavar="ADDRESS",
        help="email the CSV to this address instead of writing it to standard output",
    )
    return parser


def _day(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError("expected a day as YYYY-MM-DD") from None


def _days(value: str) -> int:
    try:
        days = int(value)
    except ValueError:
        days = 0
    if not 1 <= days <= MAX_LAST_DAYS:
        raise argparse.ArgumentTypeError(
            f"expected a whole number of days, from 1 to {MAX_LAST_DAYS}"
        )
    return days


def _recipient(value: str) -> Email:
    try:
        return Email.parse(value)
    except InvalidEmail:
        # The value is not repeated: it may be an address with a typo.
        raise argparse.ArgumentTypeError("not a valid email address") from None
