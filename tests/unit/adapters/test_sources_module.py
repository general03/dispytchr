import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from dispytchr.adapters.outbound.in_memory.sources_module import (
    InvalidSourcesModule,
    load_sources,
)
from dispytchr.domain.model.source import SourceKind

ONE_SOURCE = """
from dispytchr.domain.model.identifiers import SourceId
from dispytchr.domain.model.source import Source, SourceKind

SOURCES = (
    Source(
        id=SourceId("my-form"),
        kind=SourceKind.PUBLIC,
        allowed_origins=("https://my.example",),
        consent_wording_version="v1",
    ),
)
"""


SERVER_SOURCE = f"""
from dispytchr.domain.model.identifiers import SourceId
from dispytchr.domain.model.source import Source, SourceKind

SOURCES = (
    Source(
        id=SourceId("my-backend"),
        kind=SourceKind.SERVER,
        key_sha256="{"0" * 64}",
        consent_wording_version="v1",
    ),
)
"""


@pytest.fixture
def importable(tmp_path: Path) -> Iterator[Path]:
    """A package `my_sources` on the import path, removed afterwards."""
    package = tmp_path / "my_sources"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    sys.path.insert(0, str(tmp_path))
    yield package
    sys.path.remove(str(tmp_path))
    for name in [m for m in sys.modules if m == "my_sources" or m.startswith("my_sources.")]:
        del sys.modules[name]


def test_shipped_example_is_loaded() -> None:
    assert [s.id.value for s in load_sources("dispytchr.sources")] == ["example-signup", "my-app"]


def test_own_module_is_loaded(importable: Path) -> None:
    (importable / "mine.py").write_text(ONE_SOURCE, encoding="utf-8")

    assert [s.id.value for s in load_sources("my_sources.mine")] == ["my-form"]


def test_module_with_a_server_source_is_loaded(importable: Path) -> None:
    (importable / "mine.py").write_text(SERVER_SOURCE, encoding="utf-8")

    assert [s.kind for s in load_sources("my_sources.mine")] == [SourceKind.SERVER]


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (None, r"cannot import the sources module 'my_sources\.mine'"),
        ("OTHER = ()\n", r"my_sources\.mine\.SOURCES must be a non-empty tuple of Source"),
        (
            "SOURCES = ['not a source']\n",
            r"my_sources\.mine\.SOURCES must be a non-empty tuple of Source",
        ),
        ("SOURCES = []\n", r"my_sources\.mine\.SOURCES must be a non-empty tuple of Source"),
        ("SOURCES = ()\n", r"my_sources\.mine\.SOURCES must be a non-empty tuple of Source"),
    ],
    ids=["missing-module", "no-sources", "wrong-items", "list-not-tuple", "empty"],
)
def test_unusable_module_is_rejected_and_named(
    importable: Path, content: str | None, message: str
) -> None:
    if content is not None:
        (importable / "mine.py").write_text(content, encoding="utf-8")

    with pytest.raises(InvalidSourcesModule, match=message):
        load_sources("my_sources.mine")


@pytest.mark.parametrize("name", [".sources", ""])
def test_malformed_module_name_is_rejected_and_named(name: str) -> None:
    with pytest.raises(InvalidSourcesModule, match="cannot import the sources module"):
        load_sources(name)
