from datetime import datetime


def overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    """True if the half-open range [a_start, a_end) overlaps [b_start, b_end)."""
    return a_start < b_end and b_start < a_end
