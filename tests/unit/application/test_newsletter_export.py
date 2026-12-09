import csv
import io
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest

from dispytchr.application.ports.inbound.capture_request import IncomingCustomerRequest
from dispytchr.application.ports.inbound.newsletter_export import ExportFile, ExportPeriod
from dispytchr.application.ports.outbound.email_sender import EmailNotSent
from dispytchr.application.services.newsletter_export_file import NewsletterExportFile
from dispytchr.application.use_cases.capture_request import CaptureRequest
from dispytchr.application.use_cases.export_newsletter_contacts import ExportNewsletterContacts
from dispytchr.domain.model.contact import ConsentProof, Contact
from dispytchr.domain.model.email import Email
from dispytchr.domain.model.identifiers import ConsentId, ContactId, RequestId, SourceId
from dispytchr.domain.model.timestamp import Timestamp
from tests.unit.fakes import (
    FakeCaptureObserver,
    FakeEmailSender,
    FakeSourceCatalog,
    FakeStore,
    FixedClock,
    SequentialIds,
    example_server_source,
    example_source,
)

OWNER = Email("owner@example.org")
NOW = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)


@pytest.fixture
def store() -> FakeStore:
    return FakeStore()


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(datetime(2026, 11, 20, 9, 0, tzinfo=UTC))


@pytest.fixture
def sender() -> FakeEmailSender:
    return FakeEmailSender()


@pytest.fixture
def export(
    store: FakeStore, clock: FixedClock, sender: FakeEmailSender
) -> ExportNewsletterContacts:
    return ExportNewsletterContacts(unit_of_work=store.unit_of_work, clock=clock, sender=sender)


@pytest.fixture
def capture(store: FakeStore, clock: FixedClock) -> CaptureRequest:
    return CaptureRequest(
        sources=FakeSourceCatalog([example_source(), example_server_source()]),
        unit_of_work=store.unit_of_work,
        clock=clock,
        ids=SequentialIds(),
        observer=FakeCaptureObserver(),
    )


def submit(
    capture: CaptureRequest, email: str, consent: bool = True, source: str = "example-signup"
) -> None:
    capture.execute(IncomingCustomerRequest(source, email, newsletter_consent=consent))


def rows(file: ExportFile) -> list[list[str]]:
    return list(csv.reader(io.StringIO(file.content.decode())))


def lines(file: ExportFile) -> list[str]:
    return [row[0] for row in rows(file)]


def consenting(address: str, source: str = "example-signup") -> Contact:
    contact = Contact.new(ContactId(UUID(int=1)), Email(address), Timestamp(NOW))
    contact.record_newsletter_consent(
        ConsentProof(
            id=ConsentId(UUID(int=2)),
            granted_at=Timestamp(NOW),
            source_id=SourceId(source),
            request_id=RequestId(UUID(int=3)),
            wording_version="2026-11-v1",
        )
    )
    return contact


# Period


def test_period_since_a_day_starts_at_utc_midnight() -> None:
    period = ExportPeriod(since_day=date(2026, 12, 1))

    assert period.start(Timestamp(datetime(2026, 12, 8, tzinfo=UTC))) == Timestamp(
        datetime(2026, 12, 1, tzinfo=UTC)
    )
    assert period.describe() == "since 2026-12-01"


def test_period_of_the_last_days_counts_back_from_now() -> None:
    now = Timestamp(datetime(2026, 12, 8, 8, 0, tzinfo=UTC))
    period = ExportPeriod(last_days=7)

    assert period.start(now) == Timestamp(datetime(2026, 12, 1, 8, 0, tzinfo=UTC))
    assert period.describe() == "last 7 days"
    assert ExportPeriod(last_days=1).describe() == "last day"


def test_period_without_bounds_keeps_every_consent() -> None:
    assert ExportPeriod().start(Timestamp(datetime(2026, 12, 8, tzinfo=UTC))) is None
    assert ExportPeriod().describe() == "all consents"


def test_day_and_number_of_days_are_exclusive() -> None:
    with pytest.raises(ValueError, match="not both"):
        ExportPeriod(since_day=date(2026, 12, 1), last_days=7)


@pytest.mark.parametrize("days", [0, -1])
def test_number_of_days_is_at_least_one(days: int) -> None:
    with pytest.raises(ValueError, match="at least 1"):
        ExportPeriod(last_days=days)


# File


def test_file_holds_the_header_then_one_contact_per_line() -> None:
    file = NewsletterExportFile.build(
        [consenting("alice@example.com"), consenting("carol@example.com", "example-backend")],
        date(2026, 12, 8),
    )

    assert rows(file) == [
        ["email", "source"],
        ["alice@example.com", "example-signup"],
        ["carol@example.com", "example-backend"],
    ]
    assert (file.filename, file.count) == ("newsletter-export-2026-12-08.csv", 2)


@pytest.mark.parametrize("prefix", ["=", "+", "-"])
def test_address_read_as_a_formula_is_left_out(prefix: str) -> None:
    file = NewsletterExportFile.build(
        [consenting(f"{prefix}cmd@example.com"), consenting("alice@example.com")],
        date(2026, 12, 8),
    )

    assert (lines(file), file.count) == (["email", "alice@example.com"], 1)


def test_formula_character_elsewhere_in_the_address_is_kept() -> None:
    file = NewsletterExportFile.build([consenting("alice+news-1@example.com")], date(2026, 12, 8))

    assert lines(file) == ["email", "alice+news-1@example.com"]


def test_empty_file_holds_the_header_only() -> None:
    file = NewsletterExportFile.build([], date(2026, 12, 8))

    assert (lines(file), file.count) == (["email"], 0)


# Export


def test_only_consenting_contacts_are_listed_in_consent_order(
    capture: CaptureRequest, clock: FixedClock, export: ExportNewsletterContacts
) -> None:
    submit(capture, "carol@example.com")
    clock.advance(timedelta(minutes=1))
    submit(capture, "bob@example.com", consent=False)
    clock.advance(timedelta(minutes=1))
    submit(capture, "Alice@example.com")

    file = export.execute(ExportPeriod())

    assert lines(file) == ["email", "carol@example.com", "alice@example.com"]
    assert file.filename == "newsletter-export-2026-11-20.csv"


def test_renewed_consent_is_listed_once(
    capture: CaptureRequest, clock: FixedClock, export: ExportNewsletterContacts
) -> None:
    submit(capture, "alice@example.com")
    clock.advance(timedelta(days=1))
    submit(capture, "alice@example.com")

    assert lines(export.execute(ExportPeriod())) == ["email", "alice@example.com"]


def test_renewed_consent_keeps_the_source_that_first_granted_it(
    capture: CaptureRequest, clock: FixedClock, export: ExportNewsletterContacts
) -> None:
    submit(capture, "alice@example.com")
    clock.advance(timedelta(days=1))
    submit(capture, "alice@example.com", source="example-backend")

    assert rows(export.execute(ExportPeriod())) == [
        ["email", "source"],
        ["alice@example.com", "example-signup"],
    ]


def test_period_keeps_new_and_renewed_consents(
    capture: CaptureRequest, clock: FixedClock, export: ExportNewsletterContacts
) -> None:
    submit(capture, "alice@example.com")
    submit(capture, "dave@example.com")
    clock.current = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
    submit(capture, "carol@example.com")
    clock.current = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)
    submit(capture, "alice@example.com")

    file = export.execute(ExportPeriod(since_day=date(2026, 12, 1)))

    assert lines(file) == ["email", "alice@example.com", "carol@example.com"]


def test_nobody_consented(
    capture: CaptureRequest, clock: FixedClock, export: ExportNewsletterContacts
) -> None:
    submit(capture, "bob@example.com", consent=False)

    assert lines(export.execute(ExportPeriod())) == ["email"]


def test_export_reads_only_and_sends_nothing(
    capture: CaptureRequest,
    store: FakeStore,
    sender: FakeEmailSender,
    export: ExportNewsletterContacts,
) -> None:
    submit(capture, "alice@example.com")
    commits = store.commits

    export.execute(ExportPeriod())

    assert store.commits == commits
    assert sender.sent == []


# Sending


def test_export_is_sent_as_an_attachment(
    capture: CaptureRequest, sender: FakeEmailSender, export: ExportNewsletterContacts
) -> None:
    submit(capture, "alice@example.com")

    file = export.execute(ExportPeriod(last_days=7), send_to=OWNER)

    [email] = sender.sent
    [attachment] = email.attachments
    assert file.count == 1
    assert email.to == OWNER
    assert email.subject == "Newsletter export: 1 contact with newsletter consent, last 7 days"
    assert (attachment.filename, attachment.media_type) == (
        "newsletter-export-2026-11-20.csv",
        "text/csv",
    )
    assert attachment.content == file.content
    assert "alice@example.com" not in email.text_body + email.html_body


def test_empty_export_is_still_sent(
    sender: FakeEmailSender, export: ExportNewsletterContacts
) -> None:
    file = export.execute(ExportPeriod(), send_to=OWNER)

    [email] = sender.sent
    assert file.count == 0
    assert "0 contacts" in email.subject


def test_refused_email_is_raised_again(store: FakeStore, clock: FixedClock) -> None:
    sender = FakeEmailSender(error="smtp connection refused")
    export = ExportNewsletterContacts(unit_of_work=store.unit_of_work, clock=clock, sender=sender)

    with pytest.raises(EmailNotSent, match="smtp connection refused"):
        export.execute(ExportPeriod(), send_to=OWNER)
