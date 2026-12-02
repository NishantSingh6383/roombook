from datetime import timedelta
from itertools import islice

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..availability import get_users, load_busy
from ..db import get_db
from ..models import Room, User
from ..scheduling import IST, can_book_room, candidate_slots
from ..schemas import RoomIn, RoomOut, Slot, SuggestIn, SuggestOut

router = APIRouter(prefix="/rooms", tags=["rooms"])


@router.get("", response_model=list[RoomOut])
def list_rooms(db: Session = Depends(get_db)):
    return db.scalars(select(Room).order_by(Room.id)).all()


@router.get("/{room_id}", response_model=RoomOut)
def get_room(room_id: int, db: Session = Depends(get_db)):
    room = db.get(Room, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    return room


@router.post("", response_model=RoomOut, status_code=201)
def create_room(payload: RoomIn, db: Session = Depends(get_db)):
    room = Room(name=payload.name, capacity=payload.capacity)
    db.add(room)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A room with that name already exists")
    return room


@router.post("/{room_id}/suggest", response_model=SuggestOut)
def suggest_slots(room_id: int, payload: SuggestIn, db: Session = Depends(get_db)):
    """The first 3 free slots in this room on `date`, earliest first."""
    room = db.get(Room, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    requester = db.get(User, payload.requester_id)
    if requester is None:
        raise HTTPException(status_code=404, detail="Requester not found")
    # The requester is attending their own meeting.
    people = get_users(db, {requester.id, *payload.attendee_ids})
    if people is None:
        raise HTTPException(status_code=400, detail="Unknown attendee")
    if not can_book_room(requester.role, room.name):
        raise HTTPException(
            status_code=403, detail=f"Users with role {requester.role} can't book the {room.name}"
        )

    busy = load_busy(db, room.id, [p.id for p in people], payload.date)
    duration = timedelta(minutes=payload.duration_minutes)
    free = (
        Slot(start=start.replace(tzinfo=IST), end=end.replace(tzinfo=IST))
        for start, end in candidate_slots(payload.date, duration)
        if busy.conflict(start, end) is None
    )
    return SuggestOut(slots=list(islice(free, 3)))
