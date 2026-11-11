from dispytchr.domain.model.duplicates import duplicates


def test_values_seen_more_than_once_are_returned_sorted_and_once() -> None:
    assert duplicates(["b", "a", "b", "c", "a", "b"]) == ["a", "b"]


def test_distinct_values_have_no_duplicate() -> None:
    assert duplicates(["a", "b"]) == []
    assert duplicates([]) == []
