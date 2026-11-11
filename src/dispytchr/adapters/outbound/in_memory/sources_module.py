"""Sources declared in Python, in a module of your own kept outside dispytchr."""

import importlib

from dispytchr.domain.model.source import Source


class InvalidSourcesModule(Exception):
    pass


def load_sources(module_name: str) -> tuple[Source, ...]:
    """The `SOURCES` tuple of an importable module, e.g. `my_config.sources`."""
    try:
        module = importlib.import_module(module_name)
    except (ImportError, TypeError, ValueError) as error:  # e.g. a relative name
        raise InvalidSourcesModule(
            f"cannot import the sources module {module_name!r} ({error})"
        ) from error
    sources = getattr(module, "SOURCES", None)
    if not (isinstance(sources, tuple) and sources and all(isinstance(s, Source) for s in sources)):
        raise InvalidSourcesModule(f"{module_name}.SOURCES must be a non-empty tuple of Source")
    return sources
