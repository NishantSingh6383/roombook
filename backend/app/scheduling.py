"""Office rules for bookings. Times here are naive datetimes in office time (IST)."""

from collections.abc import Iterator
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

DAY_START = time(9, 30)
DAY_END = time(18, 30)
LUNCH_START = time(13, 0)
LUNCH_END = time(14, 0)

STEP = timedelta(minutes=15)
MIN_DURATION = timedelta(minutes=15)
MAX_DURATION = timedelta(minutes=240)
LUNCH_OK_UP_TO = timedelta(minutes=30)
CLEANING_BUFFER = timedelta(minutes=15)
NEEDS_CLEANING_OVER = timedelta(minutes=60)

# Room name -> roles that may not book it.
RESTRICTED_ROOMS = {"Board Room": {"intern"}}


def overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    """True if the half-open range [a_start, a_end) overlaps [b_start, b_end)."""
    return a_start < b_end and b_start < a_end


def room_blocked_until(start: datetime, end: datetime) -> datetime:
    """When the room is free again after a meeting, counting the cleaning buffer."""
    return end + CLEANING_BUFFER if end - start > NEEDS_CLEANING_OVER else end


def can_book_room(role: str, room_name: str) -> bool:
    return role not in RESTRICTED_ROOMS.get(room_name, set())


def rule_violation(start: datetime, end: datetime) -> str | None:
    """Why [start, end) breaks the office rules, or None if it doesn't.

    Only looks at the times themselves, not at other bookings.
    """
    duration = end - start
    if duration < MIN_DURATION or duration > MAX_DURATION or duration % STEP:
        return "Duration must be a multiple of 15 minutes, from 15 to 240"
    if start.minute % 15 or start.second or start.microsecond:
        return "Bookings must start on a 15-minute boundary"
    day = start.date()
    if day.weekday() >= 5:
        return "Bookings are only allowed Monday to Friday"
    if start < datetime.combine(day, DAY_START) or end > datetime.combine(day, DAY_END):
        return "Bookings must be within working hours (09:30-18:30 IST)"
    lunch_start = datetime.combine(day, LUNCH_START)
    lunch_end = datetime.combine(day, LUNCH_END)
    if duration > LUNCH_OK_UP_TO and overlaps(start, end, lunch_start, lunch_end):
        return "Only meetings of 30 minutes or less can overlap lunch (13:00-14:00)"
    return None


def candidate_slots(day: date, duration: timedelta) -> Iterator[tuple[datetime, datetime]]:
    """Slots on `day` that follow the office rules, earliest first. Ignores existing bookings."""
    start = datetime.combine(day, DAY_START)
    last_start = datetime.combine(day, DAY_END) - duration
    while start <= last_start:
        end = start + duration
        if rule_violation(start, end) is None:
            yield start, end
        start += STEP
