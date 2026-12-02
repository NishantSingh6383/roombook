from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..availability import get_users, load_busy, lock_for_booking
from ..db import get_db
from ..models import Booking, Room, User
from ..scheduling import can_book_room, rule_violation
from ..schemas import BookingIn, BookingOut

router = APIRouter(prefix="/bookings", tags=["bookings"])


@router.get("", response_model=list[BookingOut])
def list_bookings(
    date: date | None = None,
    room_id: int | None = None,
    db: Session = Depends(get_db),
):
    query = (
        select(Booking)
        .options(selectinload(Booking.attendees), selectinload(Booking.room))
        .order_by(Booking.start)
    )
    if date is not None:
        day_start = datetime.combine(date, time.min)
        query = query.where(Booking.start >= day_start, Booking.start < day_start + timedelta(days=1))
    if room_id is not None:
        query = query.where(Booking.room_id == room_id)
    return db.scalars(query).all()


@router.post("", response_model=BookingOut, status_code=201)
def create_booking(payload: BookingIn, db: Session = Depends(get_db)):
    room = db.get(Room, payload.room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    creator = db.get(User, payload.creator_id)
    if creator is None:
        raise HTTPException(status_code=404, detail="Creator not found")
    attendees = get_users(db, payload.attendee_ids)
    if attendees is None:
        raise HTTPException(status_code=400, detail="Unknown attendee")

    problem = rule_violation(payload.start, payload.end)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    if not can_book_room(creator.role, room.name):
        raise HTTPException(
            status_code=403, detail=f"Users with role {creator.role} can't book the {room.name}"
        )

    people = {creator.id, *(a.id for a in attendees)}
    lock_for_booking(db, room.id, people)
    busy = load_busy(db, room.id, people, payload.start.date())
    problem = busy.conflict(payload.start, payload.end)
    if problem:
        raise HTTPException(status_code=409, detail=problem)

    booking = Booking(
        room_id=room.id,
        creator_id=creator.id,
        title=payload.title,
        start=payload.start,
        end=payload.end,
        attendees=list(attendees),
    )
    db.add(booking)
    db.commit()
    db.refresh(booking)
    return booking
