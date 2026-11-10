import dataclasses
from datetime import UTC, datetime, timedelta, timezone

import pytest

from dispytchr.domain.errors import InvalidTimestamp
from dispytchr.domain.model.timestamp import Timestamp

NOW = datetime(2026, 11, 9, 12, 0, tzinfo=UTC)


def test_aware_datetime_is_accepted() -> None:
    assert Timestamp(NOW).value == NOW


def test_naive_datetime_is_rejected() -> None:
    with pytest.raises(InvalidTimestamp, match="timezone-aware"):
        Timestamp(datetime(2026, 1, 1))


def test_same_instant_in_other_zone_is_equal() -> None:
    paris = timezone(timedelta(hours=1))

    assert Timestamp(NOW) == Timestamp(datetime(2026, 11, 9, 13, 0, tzinfo=paris))


def test_timestamps_are_ordered() -> None:
    earlier, later = Timestamp(NOW), Timestamp(NOW + timedelta(seconds=1))

    assert earlier < later
    assert sorted([later, earlier]) == [earlier, later]


def test_timestamp_is_immutable() -> None:
    timestamp = Timestamp(NOW)

    with pytest.raises(dataclasses.FrozenInstanceError):
        timestamp.value = NOW  # type: ignore[misc]


def test_str_is_iso_8601() -> None:
    assert str(Timestamp(NOW)) == "2026-11-09T12:00:00+00:00"
