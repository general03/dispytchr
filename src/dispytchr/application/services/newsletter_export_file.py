import csv
import io
from collections.abc import Sequence
from datetime import date

from dispytchr.application.ports.inbound.newsletter_export import ExportFile
from dispytchr.domain.model.email import Email

HEADER = "email"
FORMULA_PREFIXES = ("=", "+", "-")
"""A spreadsheet reads a cell starting with one of them as a formula (CSV injection).

`Email` already refuses an address starting with `@`, a tab or a carriage return.
"""


class NewsletterExportFile:
    """The CSV a newsletter platform imports: a header, then one address per line.

    Addresses a spreadsheet would read as a formula are left out: they come from a public
    form, and are not real subscribers.
    """

    @staticmethod
    def build(emails: Sequence[Email], day: date) -> ExportFile:
        listed = [email.value for email in emails if not email.value.startswith(FORMULA_PREFIXES)]
        text = io.StringIO()
        writer = csv.writer(text)
        writer.writerow([HEADER])
        writer.writerows([address] for address in listed)
        return ExportFile(
            filename=f"newsletter-export-{day.isoformat()}.csv",
            content=text.getvalue().encode(),
            count=len(listed),
        )
