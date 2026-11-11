"""Email templates, `<name>.txt` and `<name>.html`, read from one directory.

`EXAMPLE_TEMPLATES_DIR` ships an example; `DISPYTCHR_TEMPLATES_DIR` names the directory used.

The text file starts with a `Subject: ...` line, then an empty line, then the text body.
"""

from pathlib import Path
from string import Template

from dispytchr.application.services.email_template import EmailTemplate

EXAMPLE_TEMPLATES_DIR = Path(__file__).parent / "templates"
SUBJECT_PREFIX = "Subject: "


class InvalidTemplate(Exception):
    pass


def load_templates(directory: Path) -> dict[str, EmailTemplate]:
    if not directory.is_dir():
        raise InvalidTemplate(f"templates directory not found: {directory}")
    names = sorted({path.stem for path in directory.iterdir() if path.suffix in {".txt", ".html"}})
    return {name: _load(directory, name) for name in names}


def _load(directory: Path, name: str) -> EmailTemplate:
    text_path, html_path = directory / f"{name}.txt", directory / f"{name}.html"
    if not (text_path.is_file() and html_path.is_file()):
        raise InvalidTemplate(f"template {name!r} needs both {name}.txt and {name}.html")
    first_line, _, text_body = text_path.read_text(encoding="utf-8").partition("\n")
    if not first_line.startswith(SUBJECT_PREFIX):
        raise InvalidTemplate(f"{name}.txt must start with a {SUBJECT_PREFIX.strip()!r} line")
    template = EmailTemplate(
        subject=first_line.removeprefix(SUBJECT_PREFIX).strip(),
        text_body=text_body.lstrip("\n"),
        html_body=html_path.read_text(encoding="utf-8"),
    )
    for part in (template.subject, template.text_body, template.html_body):
        if not Template(part).is_valid():
            raise InvalidTemplate(f"template {name!r} has a malformed placeholder")
    return template
