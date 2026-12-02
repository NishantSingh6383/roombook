import { useEffect, useRef, useState } from "react";
import { createBooking, getRooms, getUsers, suggestSlots } from "../api.js";
import { formatTime } from "../dates.js";

const DURATIONS = Array.from({ length: 16 }, (_, i) => (i + 1) * 15);

export default function FindSlot({ date, onDateChange, onBookingsChanged }) {
  const [rooms, setRooms] = useState([]);
  const [users, setUsers] = useState([]);
  const [loadError, setLoadError] = useState(null);

  const [roomId, setRoomId] = useState("");
  const [requesterId, setRequesterId] = useState("");
  const [attendeeIds, setAttendeeIds] = useState([]);
  const [duration, setDuration] = useState(30);
  const [title, setTitle] = useState("");

  const [slots, setSlots] = useState(null);
  const [searching, setSearching] = useState(false);
  const [bookingStart, setBookingStart] = useState(null);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null); // { kind: "success" | "warning", text }

  // Responses to anything but the latest search are ignored.
  const searchId = useRef(0);

  useEffect(() => {
    Promise.all([getRooms(), getUsers()])
      .then(([rooms, users]) => {
        setRooms(rooms);
        setUsers(users);
        setRoomId(String(rooms[0]?.id ?? ""));
        setRequesterId(String(users[0]?.id ?? ""));
      })
      .catch((err) => setLoadError(err.message));
  }, []);

  // Suggestions are only valid for the inputs they were made for.
  useEffect(() => {
    searchId.current += 1;
    setSlots(null);
    setSearching(false);
    setError(null);
    setNotice(null);
  }, [roomId, requesterId, attendeeIds, duration, date]);

  const room = rooms.find((r) => String(r.id) === roomId);
  const others = users.filter((u) => String(u.id) !== requesterId);
  // The requester always attends, so they're not in the checkbox list.
  const attendees = attendeeIds.filter((id) => String(id) !== requesterId);

  function toggleAttendee(id) {
    setAttendeeIds((ids) => (ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]));
  }

  async function search(notice = null) {
    const id = ++searchId.current;
    setSearching(true);
    setError(null);
    setNotice(notice);
    try {
      const result = await suggestSlots(roomId, {
        requester_id: Number(requesterId),
        attendee_ids: attendees,
        duration_minutes: duration,
        date,
      });
      if (id === searchId.current) setSlots(result.slots);
    } catch (err) {
      if (id === searchId.current) {
        setSlots(null);
        setError(err.message);
      }
    } finally {
      if (id === searchId.current) setSearching(false);
    }
  }

  async function book(slot) {
    setBookingStart(slot.start);
    setError(null);
    setNotice(null);
    try {
      await createBooking({
        room_id: Number(roomId),
        creator_id: Number(requesterId),
        attendee_ids: [Number(requesterId), ...attendees],
        title: title.trim() || "Meeting",
        start: slot.start,
        end: slot.end,
      });
      setSlots(null);
      setNotice({
        kind: "success",
        text: `Booked ${room.name}, ${formatTime(slot.start)}–${formatTime(slot.end)} on ${date}.`,
      });
      onBookingsChanged();
    } catch (err) {
      if (err.status === 409) {
        // Someone took it (or an attendee got booked) since we suggested it.
        onBookingsChanged();
        await search({
          kind: "warning",
          text: `That slot was just taken: ${err.message}. Here are fresh suggestions.`,
        });
      } else {
        setError(err.message);
      }
    } finally {
      setBookingStart(null);
    }
  }

  function onSubmit(e) {
    e.preventDefault();
    search();
  }

  if (loadError) {
    return (
      <section className="card">
        <h2>Find a slot</h2>
        <p className="error">{loadError}</p>
      </section>
    );
  }

  const busy = searching || bookingStart !== null;

  return (
    <section className="card find-slot">
      <h2>Find a slot</h2>
      <form onSubmit={onSubmit}>
        <label>
          Room
          <select value={roomId} onChange={(e) => setRoomId(e.target.value)}>
            {rooms.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Booking as
          <select value={requesterId} onChange={(e) => setRequesterId(e.target.value)}>
            {users.map((u) => (
              <option key={u.id} value={u.id}>
                {u.name} ({u.role})
              </option>
            ))}
          </select>
        </label>
        <fieldset>
          <legend>Attendees</legend>
          {others.map((u) => (
            <label key={u.id} className="checkbox">
              <input
                type="checkbox"
                checked={attendeeIds.includes(u.id)}
                onChange={() => toggleAttendee(u.id)}
              />
              {u.name}
            </label>
          ))}
        </fieldset>
        <label>
          Duration
          <select value={duration} onChange={(e) => setDuration(Number(e.target.value))}>
            {DURATIONS.map((m) => (
              <option key={m} value={m}>
                {m} min
              </option>
            ))}
          </select>
        </label>
        <label>
          Date
          <input type="date" value={date} required onChange={(e) => onDateChange(e.target.value)} />
        </label>
        <label>
          Title
          <input
            value={title}
            placeholder="Meeting"
            maxLength={200}
            onChange={(e) => setTitle(e.target.value)}
          />
        </label>
        <button type="submit" disabled={busy || !roomId || !requesterId}>
          {searching ? "Searching…" : "Find slots"}
        </button>
      </form>

      <div aria-live="polite">
        {notice && <p className={notice.kind}>{notice.text}</p>}
        {error && <p className="error">{error}</p>}
        {slots && slots.length === 0 && <p className="muted">No free slots that day.</p>}
      </div>
      {slots && slots.length > 0 && (
        <ul className="slots">
          {slots.map((slot) => (
            <li key={slot.start}>
              <span className="time">
                {formatTime(slot.start)}–{formatTime(slot.end)}
              </span>
              <button onClick={() => book(slot)} disabled={busy}>
                {bookingStart === slot.start ? "Booking…" : "Book"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
