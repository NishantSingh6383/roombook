import os
import threading
import time
from datetime import datetime

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.db import Base
from app.models import Booking
from app.routers import bookings
from app.schemas import BookingIn
from app.seed import seed

THREADS = 5  # one per user who can book any room


@pytest.fixture
def session_factory(tmp_path):
    """A real database that several connections can use at once.

    Set TEST_DATABASE_URL to run against PostgreSQL (its tables are dropped and re-created).
    """
    url = os.getenv("TEST_DATABASE_URL", f"sqlite:///{tmp_path / 'race.db'}")
    engine = create_engine(url)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with Session() as db:
        seed(db)
    yield Session
    engine.dispose()


def race(Session, payloads):
    """Book all payloads at the same moment. Returns the status code of each."""
    barrier = threading.Barrier(len(payloads))
    results = [None] * len(payloads)

    def worker(i, payload):
        with Session() as db:
            barrier.wait()
            try:
                bookings.create_booking(payload, db)
                results[i] = 201
            except HTTPException as exc:
                results[i] = exc.status_code

    threads = [threading.Thread(target=worker, args=(i, p)) for i, p in enumerate(payloads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


@pytest.fixture
def slow_check(monkeypatch):
    """Widen the gap between checking for clashes and inserting, so a race shows up every time."""
    real_load_busy = bookings.load_busy

    def load_busy(*args, **kwargs):
        busy = real_load_busy(*args, **kwargs)
        time.sleep(0.2)
        return busy

    monkeypatch.setattr(bookings, "load_busy", load_busy)


def booking(creator_id, start="10:00", end="10:30", room_id=3):
    return BookingIn(
        room_id=room_id,
        creator_id=creator_id,
        attendee_ids=[creator_id],
        start=datetime.fromisoformat(f"2026-12-10T{start}"),
        end=datetime.fromisoformat(f"2026-12-10T{end}"),
    )


def test_only_one_of_simultaneous_bookings_for_a_room_wins(session_factory, slow_check):
    payloads = [booking(creator_id=uid) for uid in (1, 2, 3, 5, 6)]
    results = race(session_factory, payloads)

    assert sorted(results) == [201] + [409] * (THREADS - 1)
    with session_factory() as db:
        on_the_day = Booking.start >= datetime(2026, 12, 10)
        count = db.scalar(select(func.count()).select_from(Booking).where(on_the_day))
    assert count == 1


def test_same_person_booked_into_two_rooms_at_once(session_factory, slow_check):
    results = race(session_factory, [booking(5, room_id=1), booking(5, room_id=3)])
    assert sorted(results) == [201, 409]


def test_different_rooms_and_people_dont_block_each_other(session_factory, slow_check):
    results = race(session_factory, [booking(1, room_id=1), booking(2, room_id=3)])
    assert results == [201, 201]
