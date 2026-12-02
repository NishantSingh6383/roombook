import pytest


def test_list_bookings_for_date(client):
    res = client.get("/bookings", params={"date": "2026-12-07"})
    assert res.status_code == 200
    bookings = res.json()
    assert len(bookings) == 8
    starts = [b["start"] for b in bookings]
    assert starts == sorted(starts)


def test_list_bookings_for_room(client):
    res = client.get("/bookings", params={"date": "2026-12-07", "room_id": 3})
    assert [b["title"] for b in res.json()] == ["Standup sync", "Retro"]


def test_create_booking(client):
    res = client.post(
        "/bookings",
        json={
            "room_id": 3,
            "creator_id": 2,
            "title": "Pairing",
            "attendee_ids": [2, 6],
            "start": "2026-12-07T15:00:00",
            "end": "2026-12-07T15:30:00",
        },
    )
    assert res.status_code == 201
    body = res.json()
    assert body["room"]["name"] == "Huddle"
    assert {a["name"] for a in body["attendees"]} == {"Ben", "Farah"}


def test_overlapping_booking_is_rejected(client):
    res = client.post(
        "/bookings",
        json={
            "room_id": 1,
            "creator_id": 1,
            "attendee_ids": [1],
            "start": "2026-12-07T10:30:00",
            "end": "2026-12-07T11:00:00",
        },
    )
    assert res.status_code == 409


def test_end_must_be_after_start(client):
    res = client.post(
        "/bookings",
        json={
            "room_id": 1,
            "creator_id": 1,
            "start": "2026-12-07T11:00:00",
            "end": "2026-12-07T10:00:00",
        },
    )
    assert res.status_code == 422


def test_unknown_room(client):
    res = client.post(
        "/bookings",
        json={
            "room_id": 99,
            "creator_id": 1,
            "start": "2026-12-07T10:00:00",
            "end": "2026-12-07T11:00:00",
        },
    )
    assert res.status_code == 404


def test_unknown_attendee(client):
    res = client.post(
        "/bookings",
        json={
            "room_id": 3,
            "creator_id": 1,
            "attendee_ids": [42],
            "start": "2026-12-07T15:00:00",
            "end": "2026-12-07T15:30:00",
        },
    )
    assert res.status_code == 400


def test_back_to_back_bookings_are_allowed(client):
    # Focus Room has "Interview debrief" 10:00-11:00 on 2026-12-08.
    asha = {"room_id": 1, "creator_id": 1, "attendee_ids": [1]}
    res = client.post(
        "/bookings",
        json={**asha, "start": "2026-12-08T11:00:00", "end": "2026-12-08T12:00:00"},
    )
    assert res.status_code == 201

    res = client.post(
        "/bookings",
        json={**asha, "start": "2026-12-08T09:30:00", "end": "2026-12-08T10:00:00"},
    )
    assert res.status_code == 201


def test_times_with_an_offset_are_converted_to_ist(client):
    res = client.post(
        "/bookings",
        json={
            "room_id": 3,
            "creator_id": 5,
            "attendee_ids": [5],
            "start": "2026-12-10T04:00:00Z",
            "end": "2026-12-10T04:30:00Z",
        },
    )
    assert res.status_code == 201
    assert res.json()["start"] == "2026-12-10T09:30:00+05:30"
    assert res.json()["end"] == "2026-12-10T10:00:00+05:30"


def test_bookings_are_returned_with_ist_offset(client):
    res = client.get("/bookings", params={"date": "2026-12-08", "room_id": 1})
    assert res.json()[0]["start"] == "2026-12-08T10:00:00+05:30"


def post_booking(client, start, end, room_id=3, creator_id=5, attendee_ids=(5,), day="2026-12-10"):
    return client.post(
        "/bookings",
        json={
            "room_id": room_id,
            "creator_id": creator_id,
            "attendee_ids": list(attendee_ids),
            "start": f"{day}T{start}",
            "end": f"{day}T{end}",
        },
    )


@pytest.mark.parametrize(
    "start, end, day",
    [
        ("10:00", "10:30", "2026-12-12"),  # Saturday
        ("09:00", "09:30", "2026-12-10"),  # before hours
        ("18:00", "19:00", "2026-12-10"),  # after hours
        ("10:10", "10:40", "2026-12-10"),  # off the 15-minute grid
        ("10:00:30", "10:30:30", "2026-12-10"),  # seconds aren't silently dropped
        ("09:30", "09:40", "2026-12-10"),  # too short
        ("14:00", "18:15", "2026-12-10"),  # too long
        ("12:30", "13:15", "2026-12-10"),  # over lunch
    ],
)
def test_office_rules_are_enforced(client, start, end, day):
    assert post_booking(client, start, end, day=day).status_code == 422


def test_short_meeting_over_lunch_is_allowed(client):
    assert post_booking(client, "13:00", "13:30").status_code == 201


def test_intern_cannot_book_board_room(client):
    res = post_booking(client, "10:00", "10:30", room_id=2, creator_id=4, attendee_ids=[4])
    assert res.status_code == 403


def test_attendee_busy_in_another_room(client):
    # Ben has "Standup sync" in the Huddle 11:45-12:15 on 2026-12-07.
    res = post_booking(client, "12:00", "12:30", room_id=1, attendee_ids=[2], day="2026-12-07")
    assert res.status_code == 409
    assert "attendee" in res.json()["detail"]


def test_cleaning_buffer_after_long_meeting(client):
    # Focus Room "Hiring panel" is 10:00-11:30 on 2026-12-07, so it is cleaned until 11:45.
    assert post_booking(client, "11:30", "12:00", room_id=1, day="2026-12-07").status_code == 409
    assert post_booking(client, "11:45", "12:15", room_id=1, day="2026-12-07").status_code == 201
