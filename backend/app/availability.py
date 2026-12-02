"""Who and what is already busy on a given day."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from .models import Booking, Room, User
from .scheduling import CLEANING_BUFFER, overlaps, room_blocked_until

Interval = tuple[datetime, datetime]


@dataclass
class Busy:
    room: list[Interval]  # includes cleaning buffers
    people: list[Interval]

    def conflict(self, start: datetime, end: datetime) -> str | None:
        """Why [start, end) can't be booked, or None if the room and everyone are free."""
        room_end = room_blocked_until(start, end)
        if any(overlaps(start, room_end, s, e) for s, e in self.room):
            return "Room is already booked for that time"
        if any(overlaps(start, end, s, e) for s, e in self.people):
            return "An attendee is already booked for that time"
        return None


def load_busy(db: Session, room_id: int, user_ids: Iterable[int], day: date) -> Busy:
    """Bookings on `day` that use the room, or that any of the users is in."""
    user_ids = list(user_ids)
    day_start = datetime.combine(day, time.min)
    day_end = day_start + timedelta(days=1)
    near_day = (Booking.start < day_end, Booking.end > day_start - CLEANING_BUFFER)

    room_bookings = db.scalars(select(Booking).where(Booking.room_id == room_id, *near_day))
    people_bookings = db.scalars(
        select(Booking).where(
            *near_day,
            or_(
                Booking.creator_id.in_(user_ids),
                Booking.attendees.any(User.id.in_(user_ids)),
            ),
        )
    )
    return Busy(
        room=[(b.start, room_blocked_until(b.start, b.end)) for b in room_bookings],
        people=[(b.start, b.end) for b in people_bookings],
    )


def get_users(db: Session, user_ids: Iterable[int]) -> list[User] | None:
    """The users with these ids, or None if any of them doesn't exist."""
    ids = set(user_ids)
    users = db.scalars(select(User).where(User.id.in_(ids))).all()
    return list(users) if len(users) == len(ids) else None


def lock_for_booking(db: Session, room_id: int, user_ids: Iterable[int]) -> None:
    """Hold off other bookings for this room and these people until the transaction ends.

    Call this before checking for clashes, so the check and the insert happen as one step.
    """
    if db.get_bind().dialect.name == "sqlite":
        # SQLite has no row locks. Any write takes its database-wide write lock, so a
        # no-op update makes every other booking wait for this transaction to finish.
        db.execute(update(Room).where(Room.id == room_id).values(id=Room.id))
        return
    db.execute(select(Room.id).where(Room.id == room_id).with_for_update())
    # Users in id order, so two bookings that share people can't deadlock.
    db.execute(
        select(User.id).where(User.id.in_(set(user_ids))).order_by(User.id).with_for_update()
    )
