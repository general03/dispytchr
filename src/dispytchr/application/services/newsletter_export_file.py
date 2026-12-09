import csv
import io
from collections.abc import Sequence
from datetime import date

from dispytchr.application.ports.inbound.newsletter_export import ExportFile
from dispytchr.domain.model.contact import ConsentPurpose, Contact

HEADER = ("email", "source")
FORMULA_PREFIXES = ("=", "+", "-")
"""A spreadsheet reads a cell starting with one of them as a formula (CSV injection).

`Email` already refuses an address starting with `@`, a tab or a carriage return.
"""


class NewsletterExportFile:
    """The CSV a newsletter platform imports: a header, then one line per contact with its
    address and the source that first granted its newsletter consent.

    Addresses a spreadsheet would read as a formula are left out: they come from a public
    form, and are not real subscribers.
    """

    @classmethod
    def build(cls, contacts: Sequence[Contact], day: date) -> ExportFile:
        rows = [cls._row(c) for c in contacts if not c.email.value.startswith(FORMULA_PREFIXES)]
        text = io.StringIO()
        writer = csv.writer(text)
        writer.writerow(HEADER)
        writer.writerows(rows)
        return ExportFile(
            filename=f"newsletter-export-{day.isoformat()}.csv",
            content=text.getvalue().encode(),
            count=len(rows),
        )

    @staticmethod
    def _row(contact: Contact) -> tuple[str, str]:
        consent = contact.consents[ConsentPurpose.NEWSLETTER]
        return contact.email.value, consent.granted_from.value
