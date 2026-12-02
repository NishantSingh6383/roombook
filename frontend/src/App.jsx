import { useState } from "react";
import DateNav from "./components/DateNav.jsx";
import RoomList from "./components/RoomList.jsx";
import BookingList from "./components/BookingList.jsx";
import FindSlot from "./components/FindSlot.jsx";

const FIRST_SEEDED_DAY = "2026-12-07";

export default function App() {
  const [date, setDate] = useState(FIRST_SEEDED_DAY);
  // Bumped when bookings change so the list reloads.
  const [bookingsVersion, setBookingsVersion] = useState(0);

  return (
    <main>
      <header>
        <h1>RoomBook</h1>
        <DateNav date={date} onChange={setDate} />
      </header>
      <div className="layout">
        <div className="sidebar">
          <RoomList />
          <FindSlot
            date={date}
            onDateChange={setDate}
            onBookingsChanged={() => setBookingsVersion((v) => v + 1)}
          />
        </div>
        <BookingList date={date} version={bookingsVersion} />
      </div>
    </main>
  );
}
