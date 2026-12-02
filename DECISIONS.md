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

**Fixed since:** #1, #4, #5 and #6 in Task 2, #2 in Task 3, and #8 in Task 4. The rest are still open.

## Task 2: `POST /rooms/{room_id}/suggest`

### Assumptions

- **The requester attends.** Their calendar is checked along with `attendee_ids`, the same way the seed data treats a booking's creator as its first attendee.
- **"Busy" means creator or attendee.** A user who created a booking is busy then even if they aren't in its attendee list.
- **The intern rule applies to whoever books**, not to attendees. An intern can attend a Board Room meeting that a manager booked. An intern requesting the Board Room gets `403` with a reason, not an empty slot list, so the UI can tell them why.
- **The cleaning buffer blocks the room only.** People can walk straight into their next meeting. It applies to meetings *over* 60 minutes (60 exactly needs none), to existing bookings as well as the suggested one, and it may run past 18:30. Cleaning after hours is fine, so a 90-minute meeting can still end at 18:30.
- **Lunch uses half-open intervals too**: 12:00–13:00 and 14:00–15:00 don't overlap lunch. A meeting of 30 minutes or less may sit anywhere in 13:00–14:00.
- **Weekends return `200` with no slots**, not an error. There is no holiday calendar.
- **Past dates and times aren't filtered.** The seed data is in the future, and a "now" check would need an injectable clock to keep tests stable. Listed under "With more time".
- **The 3 slots are alternatives, not a schedule**, so they can overlap each other (09:30, 09:45, 10:00).
- **Times without an offset are IST.** Responses always carry `+05:30`.
- Room capacity isn't checked against the number of attendees. The spec doesn't ask for it.

### Trade-offs

- **The rules are pure functions** (`scheduling.py`) and the DB lookups live in `availability.py`. The rules can be unit-tested without a database, and each rule is a line or two you can point at.
- **Brute force over candidate starts.** There are at most 36 starts a day; the day's bookings are loaded in two queries and each candidate is checked in memory. Computing free intervals by subtracting busy ranges was rejected: it's faster in theory, but harder to read and to change when a rule changes, for no real gain at this size.
- **`POST /bookings` enforces the same rules.** Otherwise `/suggest` and booking could disagree, and anyone calling the API directly could ignore lunch, buffers or the Board Room rule. Status codes: `422` breaks an office rule, `403` restricted room, `409` clashes with the room or an attendee.
- **The Board Room is identified by name** (`RESTRICTED_ROOMS`). That's simple and in one place, but renaming the room would silently drop the rule. A `restricted_roles` column on `rooms` would be better.
- **Fixed problem #1 (time zones) and #6 (seconds) from the list above** in this PR, because `/suggest` returns `+05:30` times that the UI posts straight back. Problems #4 and #5 (rules and attendee clashes not enforced on create) are fixed too.

## Task 3: preventing double booking

**Approach: lock, then check, then insert, in one transaction.** `POST /bookings` takes a row lock on the room (`SELECT ... FOR UPDATE`) before it looks for clashes. It also locks the creator's and attendees' user rows, in id order. A second request for the same room waits at the lock until the first commits. Under PostgreSQL's default READ COMMITTED it then sees the new booking and returns `409`.

SQLite has no row locks, so there a no-op `UPDATE rooms` takes the database-wide write lock instead. That serialises all bookings, which is fine for local dev.

**Why this way**
- It reuses the existing clash logic (room buffers and attendees), so there's only one definition of "clash".
- It works across processes and machines, because the lock lives in the database, unlike a Python `threading.Lock`.
- Locking users as well as the room also stops one person being double-booked into two rooms at once. Taking the locks in a fixed order (room, then users by id) avoids deadlocks.

**Rejected alternatives**
- **PostgreSQL exclusion constraint** (`EXCLUDE USING gist (room_id WITH =, tsrange(start, blocked_until) WITH &&)`): this is the most airtight option, because no code path can bypass it. But it's Postgres-only (tests run on SQLite), it needs the buffer stored as a column, and it can't express "no attendee in two places". It's the next step as defence in depth (see "With more time").
- **SERIALIZABLE isolation with retries**: correct on Postgres, but it needs a retry loop around every booking, and it behaves differently on SQLite.
- **Unique constraint on `(room_id, start)`**: only catches identical start times, not overlaps.
- **An in-process lock**: breaks with more than one worker.

**Where it stops working**
- **Writes that skip this code path.** A script or another service inserting into `bookings` isn't covered. Only a DB constraint protects against that.
- **Higher isolation levels.** Under REPEATABLE READ or SERIALIZABLE, the waiting transaction gets a serialization error instead of seeing the new row. That would be a `500`, not a `409`.
- **SQLite under load.** The whole database is locked per booking, and a request that waits longer than the 5 s busy timeout fails with "database is locked" (`500`). It's fine for dev, not for production.
- **Throughput per room is serialised.** That's harmless for meeting rooms, but it would matter for a hot shared resource.
- **Several databases, or writes to replicas**, wouldn't share the lock.

**Tests.** `test_concurrency.py` starts 5 threads that book the same slot through a barrier, against a real database file (the in-memory test DB is a single shared connection, so it can't race). A short sleep between the check and the insert makes the race show up every run. Without the lock all 5 succeed; with it exactly one does. It also covers the same person booked into two rooms at once, and different rooms not blocking each other. By default it runs on SQLite. With `TEST_DATABASE_URL` set to a PostgreSQL URL it runs on Postgres. It was run there (PostgreSQL 16) during development: it fails without the lock and passed 8 out of 8 runs with it.

## Task 4: "Find a slot" form

- **One date for the whole page.** The form's date input and the header's date picker share state, so the bookings list always shows the day you're searching. After a booking you can see it appear.
- **"Booking as" is a dropdown**, because there's no login. The requester always attends, so they're left out of the attendee checkboxes. In a real app it would come from the session.
- **Slot taken between showing and clicking.** A `409` on book shows a warning with the server's reason, reloads the bookings list (so you can see what took the slot), and fetches fresh suggestions automatically. The server re-checks everything at booking time, so the UI doesn't need to be clever. An attendee booked elsewhere in the meantime is handled the same way.
- **Loading and errors.** The buttons are disabled while a search or booking is in flight, and the clicked slot shows "Booking…". Other errors (e.g. `403` for an intern and the Board Room) show the server's message.
- **Stale responses.** Changing any input clears the suggestions and invalidates an in-flight search, so a slow response for old inputs can't show up as an answer for new ones. Problem #8 in `BookingList` is fixed the same way, with an effect cleanup flag.
- **No frontend tests.** The flows were tested by hand against the running app: the spec example, the taken slot, the intern error, phone width. Adding a test runner didn't fit the time box; see below.

## With more time

- **PostgreSQL exclusion constraint** on bookings, as a second line of defence behind the row locks, so no code path can double-book a room.
- **Frontend tests** (Vitest + React Testing Library) for the `409` flow and stale-response handling.
- **Don't suggest past slots**: inject a clock so "now" can be fixed in tests.
- **Authentication**: take the requester from the session instead of the request body.
- **Alembic migrations**, and a `restricted_roles` column on rooms instead of matching the Board Room by name.
- Return `503` instead of `500` when SQLite's lock times out. Default `SIMULATED_LATENCY_MS` to 0.
- Search several days or several rooms at once ("anything free tomorrow afternoon?").
- CI running `pytest` and `npm run build` on every PR.

## AI usage

- **Tool:** Claude Code (Anthropic), in the terminal and the desktop app. I used it heavily, not just for autocomplete. It wrote most of the code, the tests and this document, set up the toolchain, ran the tests, and drove the app in a browser to check the UI. I set the direction: one PR per task, small commits, an honest record of where it went wrong.
- **Task 1:** it found the `<=` in `overlaps`, wrote the regression tests, and drafted the "other problems" list by reading the codebase.
- **Task 2:** it drafted the rules, the endpoint and the tests. Before trusting the code, it worked out the spec's example by hand against the seed data: for the Board Room the answer is 14:00 and 14:15 only (13:15 is ruled out by lunch, 14:30 clashes with the Quarterly review). The endpoint returns exactly that.
- **Task 3:** it compared the locking options and picked row locks over an exclusion constraint, for the reasons above. It wrote the race test first and confirmed it failed on the old code (all 5 bookings succeeded) before adding the fix.
- **Task 4:** it wrote the form and tested the flows in a browser against the running app.

### Where the AI was wrong

- **A test that would have broken later (Task 1).** Its first regression test booked Focus Room 11:30–12:00 straight after the 10:00–11:30 "Hiring panel". That passed at the time, but the panel is 90 minutes, so under Task 2's cleaning-buffer rule the room isn't free until 11:45. The test would have failed as soon as the rules were enforced, and looked like a regression. It was replaced with the exact case from the bug report (a 60-minute meeting, no buffer).
- **The same mistake again (Task 2).** A test fixture set up its day with a 09:30–13:30 booking, which crosses lunch. It only passed because `POST /bookings` didn't enforce the rules yet. Fixtures now only use bookings that are valid under the rules.
- **A verification step that proved nothing (Task 3).** To show the race test catches the bug on PostgreSQL, it ran `git stash` to remove the fix. The fix was already committed, so nothing was stashed and the "without the lock" run still had the lock. It passed, which could have been read as "the test doesn't detect the race on Postgres". Re-running against the pre-fix files from `main` gave the expected failure.
- **UI gaps found in browser testing (Task 4).** After a `409` its first version fetched new suggestions but left the bookings list stale, so you couldn't see what had taken your slot. It also showed the "just taken" message in the same green as a success. Both are fixed.
