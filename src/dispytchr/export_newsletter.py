"""Composition root of the `dispytchr-export-newsletter` command."""

from dispytchr.adapters.inbound.newsletter_export import export_newsletter
from dispytchr.bootstrap import bootstrap


def main() -> None:
    export_newsletter(lambda: bootstrap().use_cases.export_newsletter_contacts)
