from datetime import UTC, datetime, timedelta

from dispytchr.adapters.outbound.system import SystemClock, UuidV7Generator
from dispytchr.application.ports.outbound.clock import Clock
from dispytchr.application.ports.outbound.id_generator import IdGenerator


def test_system_clock_is_utc_and_current() -> None:
    clock: Clock = SystemClock()

    now = clock.now()

    assert now.value.tzinfo is UTC
    assert abs(datetime.now(UTC) - now.value) < timedelta(seconds=5)


def test_generated_ids_are_version_7_unique_and_time_ordered() -> None:
    ids: IdGenerator = UuidV7Generator()

    generated = [ids.new_id() for _ in range(1000)]

    assert all(u.version == 7 for u in generated)
    assert len(set(generated)) == 1000
    assert generated == sorted(generated)
