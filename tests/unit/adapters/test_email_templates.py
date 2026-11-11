from pathlib import Path

import pytest

from dispytchr.adapters.outbound.email.templates import (
    EXAMPLE_TEMPLATES_DIR,
    InvalidTemplate,
    load_templates,
)
from dispytchr.domain.model.email import Email


def write(directory: Path, name: str, text: str, html: str = "<p>$url</p>") -> None:
    (directory / f"{name}.txt").write_text(text, encoding="utf-8")
    (directory / f"{name}.html").write_text(html, encoding="utf-8")


def test_example_template_is_shipped_with_its_placeholder() -> None:
    template = load_templates(EXAMPLE_TEMPLATES_DIR)["welcome"]

    assert template.subject
    assert template.placeholders == {"link_url"}
    email = template.render(Email("a@example.com"), {"link_url": "https://files.example/guide.pdf"})
    assert "https://files.example/guide.pdf" in email.text_body
    assert 'href="https://files.example/guide.pdf"' in email.html_body


def test_subject_line_is_split_from_the_text_body(tmp_path: Path) -> None:
    write(tmp_path, "welcome", "Subject: Welcome $name\n\nHello $name\n")

    template = load_templates(tmp_path)["welcome"]

    assert template.subject == "Welcome $name"
    assert template.text_body == "Hello $name\n"
    assert template.placeholders == {"name", "url"}


def test_empty_directory_has_no_template(tmp_path: Path) -> None:
    assert load_templates(tmp_path) == {}


def test_text_without_subject_line_is_rejected(tmp_path: Path) -> None:
    write(tmp_path, "welcome", "Hello\n")

    with pytest.raises(InvalidTemplate, match=r"welcome\.txt"):
        load_templates(tmp_path)


@pytest.mark.parametrize("missing", [".txt", ".html"])
def test_template_needs_both_parts(tmp_path: Path, missing: str) -> None:
    write(tmp_path, "welcome", "Subject: Hi\n\nHello\n")
    (tmp_path / f"welcome{missing}").unlink()

    with pytest.raises(InvalidTemplate, match="welcome"):
        load_templates(tmp_path)


def test_malformed_placeholder_is_rejected(tmp_path: Path) -> None:
    write(tmp_path, "welcome", "Subject: Hi\n\nCost: $ 5\n")

    with pytest.raises(InvalidTemplate, match="placeholder"):
        load_templates(tmp_path)


def test_missing_directory_is_rejected_and_named(tmp_path: Path) -> None:
    missing = tmp_path / "nowhere"

    with pytest.raises(InvalidTemplate, match="nowhere"):
        load_templates(missing)
