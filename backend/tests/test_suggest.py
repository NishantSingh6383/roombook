# Seed ids. Users: 1 Asha, 2 Ben, 3 Chen (manager), 4 Divya (intern), 5 Eli, 6 Farah.
# Rooms: 1 Focus Room, 2 Board Room, 3 Huddle.
# 2026-12-10 is a Thursday with no seed bookings.
FOCUS, BOARD, HUDDLE = 1, 2, 3
ASHA, BEN, CHEN, DIVYA, ELI, FARAH = 1, 2, 3, 4, 5, 6
EMPTY_DAY = "2026-12-10"


def suggest(client, room_id, requester_id, duration, date=EMPTY_DAY, attendee_ids=()):
    return client.post(
        f"/rooms/{room_id}/suggest",
        json={
            "requester_id": requester_id,
            "attendee_ids": list(attendee_ids),
            "duration_minutes": duration,
            "date": date,
        },
    )


def starts(res):
    assert res.status_code == 200, res.text
    return [slot["start"][11:16] for slot in res.json()["slots"]]


def book(client, room_id, user_id, start, end, date=EMPTY_DAY):
    res = client.post(
        "/bookings",
        json={
            "room_id": room_id,
            "creator_id": user_id,
            "attendee_ids": [user_id],
            "start": f"{date}T{start}:00",
            "end": f"{date}T{end}:00",
        },
    )
    assert res.status_code == 201, res.text


def test_example_from_the_spec(client):
    res = suggest(client, BOARD, CHEN, 45, date="2026-12-07", attendee_ids=[ASHA, BEN])
    assert res.json() == {
        "slots": [
            {"start": "2026-12-07T14:00:00+05:30", "end": "2026-12-07T14:45:00+05:30"},
            {"start": "2026-12-07T14:15:00+05:30", "end": "2026-12-07T15:00:00+05:30"},
        ]
    }


def test_returns_first_three_slots_on_15_minute_grid(client):
    assert starts(suggest(client, HUDDLE, ELI, 60)) == ["09:30", "09:45", "10:00"]


def test_slot_can_start_when_a_room_booking_ends(client):
    book(client, HUDDLE, ASHA, "09:30", "10:00")
    assert starts(suggest(client, HUDDLE, ELI, 30))[0] == "10:00"


def test_attendee_busy_in_another_room(client):
    book(client, FOCUS, ASHA, "09:30", "10:30")
    assert starts(suggest(client, HUDDLE, ELI, 30, attendee_ids=[ASHA]))[0] == "10:30"


def test_requester_counts_as_an_attendee(client):
    book(client, FOCUS, CHEN, "09:30", "10:00")
    assert starts(suggest(client, HUDDLE, CHEN, 30))[0] == "10:00"


def test_cleaning_buffer_after_existing_long_meeting(client):
    book(client, HUDDLE, ASHA, "09:30", "11:00")  # 90 minutes, room needs cleaning until 11:15
    assert starts(suggest(client, HUDDLE, ELI, 30))[0] == "11:15"


def test_no_cleaning_buffer_after_exactly_one_hour(client):
    book(client, HUDDLE, ASHA, "09:30", "10:30")
    assert starts(suggest(client, HUDDLE, ELI, 30))[0] == "10:30"


def test_cleaning_buffer_after_the_suggested_meeting(client):
    book(client, HUDDLE, ASHA, "11:00", "11:30")
    # 90 minutes at 09:30 would end at 11:00, but the room needs cleaning until 11:15.
    assert starts(suggest(client, HUDDLE, ELI, 90))[0] == "11:30"
    # An hour-long meeting needs no buffer, so it can end right at 11:00.
    assert "10:00" in starts(suggest(client, HUDDLE, ELI, 60, attendee_ids=[]))[:3]


def test_lunch_hour(client):
    book(client, HUDDLE, ASHA, "09:30", "12:30")  # cleaning until 12:45
    assert starts(suggest(client, HUDDLE, ELI, 45)) == ["14:00", "14:15", "14:30"]
    assert starts(suggest(client, HUDDLE, ELI, 30)) == ["12:45", "13:00", "13:15"]


def test_intern_cannot_book_board_room(client):
    assert suggest(client, BOARD, DIVYA, 30).status_code == 403


def test_intern_can_book_other_rooms_and_attend_board_room(client):
    assert suggest(client, HUDDLE, DIVYA, 30).status_code == 200
    assert suggest(client, BOARD, CHEN, 30, attendee_ids=[DIVYA]).status_code == 200


def test_fewer_than_three_slots(client):
    book(client, HUDDLE, ASHA, "09:30", "12:30")  # cleaning until 12:45
    book(client, HUDDLE, ASHA, "12:45", "13:15")
    book(client, HUDDLE, ASHA, "13:15", "13:45")
    book(client, HUDDLE, ASHA, "14:00", "18:00")  # cleaning until 18:15
    assert starts(suggest(client, HUDDLE, ELI, 15)) == ["13:45", "18:15"]


def test_no_slots_at_weekends(client):
    assert starts(suggest(client, HUDDLE, ELI, 30, date="2026-12-12")) == []


def test_invalid_durations(client):
    for minutes in (0, 10, 50, 255):
        assert suggest(client, HUDDLE, ELI, minutes).status_code == 422


def test_unknown_room_requester_or_attendee(client):
    assert suggest(client, 99, ELI, 30).status_code == 404
    assert suggest(client, HUDDLE, 99, 30).status_code == 404
    assert suggest(client, HUDDLE, ELI, 30, attendee_ids=[99]).status_code == 400
