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
