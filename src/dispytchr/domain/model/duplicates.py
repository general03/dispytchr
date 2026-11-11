from collections import Counter
from collections.abc import Iterable


def duplicates(values: Iterable[str]) -> list[str]:
    """The values that appear more than once, sorted."""
    return sorted(value for value, count in Counter(values).items() if count > 1)
