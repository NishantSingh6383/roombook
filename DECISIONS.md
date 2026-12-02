# Decisions

## Task 1: back-to-back bookings

**Cause.** `scheduling.overlaps` compared with `<=`, so it treated `[10:00, 11:00)` and `[11:00, 12:00)` as clashing. The spec says intervals are half-open, so the comparison has to be strict: `a_start < b_end and b_start < a_end`.

**Tests.** `test_back_to_back_bookings_are_allowed` books the exact case from the report against seed data: Focus Room has 10:00–11:00 on 2026-12-08, and 11:00–12:00 and 09:30–10:00 must both succeed. `test_scheduling.py` checks `overlaps` directly, including the reversed case and identical ranges.

### Other problems found

Severity: **High** = wrong data or a security hole in normal use; **Medium** = wrong under some inputs or load; **Low** = hygiene / future risk.

| # | Problem | Where | Severity |
|---|---|---|---|
| 1 | **Time zones are dropped, not converted.** `normalise_datetime` does `value.replace(tzinfo=None)`, so `06:30Z` is stored as 06:30 instead of 12:00 IST. Any client that doesn't send IST gets the wrong slot booked. Responses are also naive, so a client can't tell what zone they're in. | `schemas.BookingIn` | High |
| 2 | **Check-then-insert race.** Two concurrent `POST /bookings` can both pass the overlap check and both insert. (Task 3.) | `routers/bookings.py` | High |
| 3 | **No authentication.** `creator_id` comes from the request body, so anyone can book as anyone. Fine for a take-home, but it's the first thing to fix for real use. | API-wide | High (in prod) |
| 4 | **Office rules aren't enforced on `POST /bookings`.** It accepts weekends, 03:00–04:00, 7-minute or 10-hour meetings, interns in the Board Room, and the lunch rule. Only `/suggest` (Task 2) would know them. | `routers/bookings.py` | Medium |
| 5 | **Attendee clashes aren't checked on create.** A person can be booked into two rooms at once. | `routers/bookings.py` | Medium |
| 6 | **Seconds are silently truncated.** `10:00:59` becomes `10:00` instead of being rejected, so the stored booking differs from what was sent. | `schemas.BookingIn` | Low |
| 7 | **Overlap check loads every booking the room has ever had** and compares in Python. Gets slower forever; should be a range query in SQL. | `routers/bookings.py` | Medium (perf) |
| 8 | **Stale responses can overwrite fresh ones in the UI.** `BookingList` doesn't ignore or abort an old request when `date` changes. With the 0–800 ms simulated latency, clicking → twice quickly can show day N+1's bookings under day N+2's heading. | `BookingList.jsx` | Medium |
| 9 | **Simulated latency is on by default (800 ms).** If `SIMULATED_LATENCY_MS` isn't set in a deployed environment, every GET is slowed. Should default to 0 and be opted into for dev. | `main.py` | Low |
| 10 | **Creator isn't required to be an attendee**, and capacity isn't checked against the number of attendees. | `routers/bookings.py` | Low |
| 11 | **No DB-level integrity on bookings**: no `CHECK (end > start)`, no exclusion constraint. Any code path other than this endpoint can write bad rows. | `models.py` | Low |
| 12 | **Schema is managed by `create_all`**, with no migrations (e.g. Alembic). Any column change needs a manual reset. | `main.py` | Low |
| 13 | **`python -m app.seed` runs `drop_all` against whatever `DATABASE_URL` is set.** Pointing it at a shared DB wipes it with no prompt. | `seed.py` | Low |
| 14 | `ondelete="CASCADE"` on `booking_attendees` doesn't work on SQLite unless `PRAGMA foreign_keys=ON` is set. | `models.py` / `db.py` | Low |
| 15 | The `date` query parameter shadows the `date` type inside `list_bookings`. Harmless today but a trap for the next edit. | `routers/bookings.py` | Low |

## AI usage

- **Tool:** Claude Code (Anthropic), used as a pair programmer in the terminal. I reviewed every change and ran the tests myself.
- **Task 1:** it located the `<=` in `overlaps`, drafted the regression tests, and did a first pass over the codebase for the "other problems" list, which I then checked against the code and graded.
- **Where it was wrong:** its first regression test booked Focus Room 11:30–12:00 straight after the 10:00–11:30 "Hiring panel". That passes today, but the panel is 90 minutes long, so under Task 2's cleaning-buffer rule the room isn't free until 11:45. The test would have broken as soon as the rules were enforced, and it would have looked like a regression. I replaced it with the exact case from the bug report (a 60-minute meeting, no buffer).
