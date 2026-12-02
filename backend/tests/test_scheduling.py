from datetime import date, datetime, timedelta

import pytest

from app.scheduling import (
    can_book_room,
    candidate_slots,
    overlaps,
    room_blocked_until,
    rule_violation,
)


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


def times(slots):
    return [(s.strftime("%H:%M"), e.strftime("%H:%M")) for s, e in slots]


THURSDAY = date(2026, 12, 10)


def test_candidate_slots_follow_15_minute_grid_within_hours():
    slots = list(candidate_slots(THURSDAY, timedelta(minutes=30)))
    assert times(slots[:3]) == [("09:30", "10:00"), ("09:45", "10:15"), ("10:00", "10:30")]
    assert times(slots[-1:]) == [("18:00", "18:30")]
    assert all(s.minute % 15 == 0 for s, _ in slots)


def test_candidate_slots_skip_lunch_for_meetings_over_30_minutes():
    starts = [s.strftime("%H:%M") for s, _ in candidate_slots(THURSDAY, timedelta(minutes=45))]
    assert "12:15" in starts  # ends at 13:00
    assert "12:30" not in starts
    assert "13:45" not in starts
    assert "14:00" in starts


def test_candidate_slots_allow_short_meetings_over_lunch():
    starts = [s.strftime("%H:%M") for s, _ in candidate_slots(THURSDAY, timedelta(minutes=30))]
    assert {"12:45", "13:00", "13:30"} <= set(starts)


def test_no_candidate_slots_at_weekends():
    assert list(candidate_slots(date(2026, 12, 12), timedelta(minutes=30))) == []


def test_longest_meeting_fits_the_afternoon():
    slots = list(candidate_slots(THURSDAY, timedelta(minutes=240)))
    assert times(slots) == [
        ("14:00", "18:00"),
        ("14:15", "18:15"),
        ("14:30", "18:30"),
    ]


@pytest.mark.parametrize(
    "start, end, problem",
    [
        ("09:30", "09:40", "Duration"),
        ("09:30", "14:00", "Duration"),  # 270 minutes
        ("09:40", "09:55", "15-minute boundary"),
        ("09:15", "09:45", "working hours"),
        ("18:15", "18:45", "working hours"),
        ("12:30", "13:15", "lunch"),
        ("13:45", "14:15", None),  # 30 minutes, so lunch is fine
        ("12:00", "13:00", None),  # ends as lunch starts
    ],
)
def test_rule_violation(start, end, problem):
    result = rule_violation(at(start), at(end))
    if problem is None:
        assert result is None
    else:
        assert problem in result


def test_weekend_is_a_violation():
    sat = datetime(2026, 12, 12, 10, 0)
    assert "Monday to Friday" in rule_violation(sat, sat + timedelta(minutes=30))


def test_cleaning_buffer_only_after_meetings_over_an_hour():
    assert room_blocked_until(at("10:00"), at("11:00")) == at("11:00")
    assert room_blocked_until(at("10:00"), at("11:15")) == at("11:30")


def test_interns_cannot_book_the_board_room():
    assert not can_book_room("intern", "Board Room")
    assert can_book_room("intern", "Huddle")
    assert can_book_room("manager", "Board Room")
