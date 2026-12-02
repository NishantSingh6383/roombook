from datetime import datetime

import pytest

from app.scheduling import overlaps


def at(hhmm: str) -> datetime:
    return datetime.fromisoformat(f"2026-12-07T{hhmm}")


@pytest.mark.parametrize(
    "a, b, expected",
    [
        (("10:00", "11:00"), ("11:00", "12:00"), False),  # back to back
        (("11:00", "12:00"), ("10:00", "11:00"), False),  # back to back, reversed
        (("10:00", "11:00"), ("10:30", "11:30"), True),  # partial overlap
        (("10:00", "12:00"), ("10:30", "11:00"), True),  # containment
        (("10:00", "11:00"), ("10:00", "11:00"), True),  # identical
        (("10:00", "11:00"), ("12:00", "13:00"), False),  # apart
    ],
)
def test_overlaps_uses_half_open_intervals(a, b, expected):
    assert overlaps(at(a[0]), at(a[1]), at(b[0]), at(b[1])) is expected
