import logging
from datetime import date

import pytest

from dispytchr.adapters.inbound.newsletter_export import export_newsletter
from dispytchr.application.ports.inbound.newsletter_export import (
    ExportFile,
    ExportNewsletterContactsPort,
    ExportPeriod,
)
from dispytchr.application.ports.outbound.email_sender import EmailNotSent
from dispytchr.domain.model.email import Email

CSV = b"email\r\nalice@example.com\r\ncarol@example.com\r\n"


class FakeExport:
    """Records each call, then answers with a 2-contact file or raises `error`."""

    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[tuple[ExportPeriod, Email | None]] = []
        self.error = error

    def execute(self, period: ExportPeriod, send_to: Email | None = None) -> ExportFile:
        self.calls.append((period, send_to))
        if self.error is not None:
            raise self.error
        return ExportFile("newsletter-export-2026-12-02.csv", CSV, 2)


def never_built() -> ExportNewsletterContactsPort:
    raise AssertionError("the use case must not be built")


def exported(caplog: pytest.LogCaptureFixture) -> list[tuple[object, object]]:
    return [
        (getattr(r, "count", None), getattr(r, "sent", None))
        for r in caplog.records
        if r.getMessage() == "newsletter exported"
    ]


def test_writes_the_csv_to_standard_output(
    capsysbinary: pytest.CaptureFixture[bytes], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    export = FakeExport()

    export_newsletter(lambda: export, [])

    assert capsysbinary.readouterr().out == CSV
    assert export.calls == [(ExportPeriod(), None)]
    assert exported(caplog) == [(2, False)]
    assert "alice@example.com" not in caplog.text


@pytest.mark.parametrize(
    ("argv", "period"),
    [
        (["--since", "2026-12-01"], ExportPeriod(since_day=date(2026, 12, 1))),
        (["--last-days", "7"], ExportPeriod(last_days=7)),
        (["--last-days", "36500"], ExportPeriod(last_days=36500)),
    ],
)
def test_period_options(
    argv: list[str], period: ExportPeriod, capsysbinary: pytest.CaptureFixture[bytes]
) -> None:
    export = FakeExport()

    export_newsletter(lambda: export, argv)

    assert export.calls == [(period, None)]


@pytest.mark.parametrize(
    ("argv", "option"),
    [
        (["--since", "01/12/2026"], "--since"),
        (["--last-days", "0"], "--last-days"),
        (["--last-days", "seven"], "--last-days"),
        (["--last-days", "36501"], "--last-days"),
        (["--since", "2026-12-01", "--last-days", "7"], "--last-days"),
        (["--send-to", "owner"], "--send-to"),
    ],
)
def test_invalid_option_stops_before_building_anything(
    argv: list[str], option: str, capsysbinary: pytest.CaptureFixture[bytes]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        export_newsletter(never_built, argv)

    assert exit_info.value.code == 2
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert f"argument {option}".encode() in captured.err


def test_invalid_recipient_is_not_repeated(capsysbinary: pytest.CaptureFixture[bytes]) -> None:
    with pytest.raises(SystemExit):
        export_newsletter(never_built, ["--send-to", "owner@example"])

    assert b"owner@example" not in capsysbinary.readouterr().err


def test_send_to_emails_the_export_instead_of_writing_it(
    capsysbinary: pytest.CaptureFixture[bytes], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    export = FakeExport()

    export_newsletter(lambda: export, ["--last-days", "7", "--send-to", "Owner@Example.org"])

    assert export.calls == [(ExportPeriod(last_days=7), Email("owner@example.org"))]
    assert capsysbinary.readouterr().out == b""
    assert exported(caplog) == [(2, True)]
    assert "owner@example.org" not in caplog.text.lower()


def test_email_refused_exits_with_its_summary(capsysbinary: pytest.CaptureFixture[bytes]) -> None:
    export = FakeExport(EmailNotSent("smtp connection refused"))

    with pytest.raises(SystemExit) as exit_info:
        export_newsletter(lambda: export, ["--send-to", "owner@example.org"])

    assert exit_info.value.code == "newsletter export not sent: smtp connection refused"


class DatabaseDown(Exception):
    pass


def test_unexpected_error_is_logged_without_its_message(
    capsysbinary: pytest.CaptureFixture[bytes], caplog: pytest.LogCaptureFixture
) -> None:
    export = FakeExport(DatabaseDown("contact alice@example.com rejected"))

    with pytest.raises(SystemExit) as exit_info:
        export_newsletter(lambda: export, [])

    assert exit_info.value.code == 1
    assert capsysbinary.readouterr().out == b""
    [record] = caplog.records
    assert record.getMessage() == "unhandled error"
    assert getattr(record, "exception.type") == "DatabaseDown"
    assert "alice@example.com" not in caplog.text
