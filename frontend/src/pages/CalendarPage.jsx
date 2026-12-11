import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, getCachedData, setCachedData } from "../api/client";
import { BookingCard } from "../components/BookingCard";
import { useAuth } from "../context/AuthContext";
import {
  formatDate,
  getCurrentMonthYYYYMM,
  getTodayISO,
} from "../utils/format";

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

function shiftMonth(monthStr, delta) {
  const [y, m] = monthStr.split("-").map(Number);
  const dt = new Date(y, m - 1 + delta, 1);
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}`;
}

function formatMonthTitle(monthStr) {
  const [y, m] = monthStr.split("-").map(Number);
  return new Date(y, m - 1, 1).toLocaleDateString("en-IN", {
    month: "long",
    year: "numeric",
  });
}

export function CalendarPage() {
  const navigate = useNavigate();
  const { username } = useAuth();
  const todayISO = getTodayISO();

  const [month, setMonth] = useState(getCurrentMonthYYYYMM());
  const cacheKey = `calendar:${month}`;
  const [selectedDate, setSelectedDate] = useState(todayISO);
  const [calData, setCalData] = useState(() => getCachedData(`calendar:${getCurrentMonthYYYYMM()}`));
  const [loading, setLoading] = useState(() => !getCachedData(`calendar:${getCurrentMonthYYYYMM()}`));
  const [error, setError] = useState("");
  const [showFullMonth, setShowFullMonth] = useState(true);

  const loadMonth = useCallback(async () => {
    const cached = getCachedData(cacheKey);
    if (cached) {
      setCalData(cached);
      setLoading(false);
    } else {
      setLoading(true);
    }
    setError("");
    try {
      const data = await api.getCalendar(month);
      setCalData(data);
      setCachedData(cacheKey, data);
    } catch (err) {
      if (!cached) setError(err.message || "Failed to load calendar.");
    } finally {
      setLoading(false);
    }
  }, [cacheKey, month]);

  useEffect(() => {
    void loadMonth();
  }, [loadMonth]);

  const cells = useMemo(() => {
    const [y, m] = month.split("-").map(Number);
    const firstWeekday = new Date(y, m - 1, 1).getDay();
    const totalDays = new Date(y, m, 0).getDate();
    const arr = [];
    for (let i = 0; i < firstWeekday; i += 1) {
      arr.push({ day: null, iso: null });
    }
    for (let d = 1; d <= totalDays; d += 1) {
      arr.push({
        day: d,
        iso: `${month}-${String(d).padStart(2, "0")}`,
      });
    }
    while (arr.length % 7 !== 0) {
      arr.push({ day: null, iso: null });
    }
    return arr;
  }, [month]);

  // Quick 7-day strip around selected date for Screen 2 aesthetic
  const stripDays = useMemo(() => {
    const base = new Date(`${selectedDate}T00:00:00`);
    const list = [];
    for (let offset = -2; offset <= 4; offset += 1) {
      const d = new Date(base);
      d.setDate(base.getDate() + offset);
      const iso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(
        2,
        "0"
      )}-${String(d.getDate()).padStart(2, "0")}`;
      list.push({
        iso,
        dayNum: d.getDate(),
        weekday: WEEKDAYS[d.getDay()],
      });
    }
    return list;
  }, [selectedDate]);

  const selectedBookings = useMemo(() => {
    if (!calData) return [];
    return calData.bookings.filter((b) => b.event_date === selectedDate);
  }, [calData, selectedDate]);

  const goMonth = (nextMonth) => {
    setMonth(nextMonth);
    if (!selectedDate.startsWith(nextMonth)) {
      setSelectedDate(`${nextMonth}-01`);
    }
  };

  const initial = (username || "O").slice(0, 1).toUpperCase();

  return (
    <div>
      <header className="top-header">
        <div className="top-header-left">
          <button
            type="button"
            className="icon-circle-btn"
            aria-label="Home"
            onClick={() => navigate("/dashboard")}
          >
            <svg width="18" height="18" viewBox="0 0 18 18" fill="currentColor">
              <circle cx="5" cy="5" r="1.7" />
              <circle cx="13" cy="5" r="1.7" />
              <circle cx="5" cy="13" r="1.7" />
              <circle cx="13" cy="13" r="1.7" />
            </svg>
          </button>
          <h1 className="top-header-title">Calendar</h1>
        </div>
        <button
          type="button"
          className="avatar-btn"
          aria-label="Settings"
          onClick={() => navigate("/settings")}
        >
          {initial}
          <span className="avatar-dot" />
        </button>
      </header>

      <main className="page-body">
        <div className="date-strip">
          {stripDays.map((d) => {
            const active = d.iso === selectedDate;
            const marker = calData?.marked_dates?.[d.iso];
            return (
              <button
                key={d.iso}
                type="button"
                className={`date-pill ${active ? "active" : ""}`}
                onClick={() => {
                  setSelectedDate(d.iso);
                  if (!d.iso.startsWith(month)) {
                    setMonth(d.iso.slice(0, 7));
                  }
                }}
              >
                <span style={{ fontSize: 17, fontWeight: 800 }}>{d.dayNum}</span>
                <span style={{ fontSize: 11, fontWeight: 600, opacity: 0.85 }}>
                  {d.weekday}
                </span>
                {marker ? (
                  <span
                    style={{
                      fontSize: 11,
                      fontWeight: 800,
                      marginTop: 2,
                    }}
                  >
                    {active ? "🔔" : `• ${marker.count}`}
                  </span>
                ) : null}
              </button>
            );
          })}
        </div>

        <div className="section-head" style={{ marginTop: 4 }}>
          <h2 className="section-title">{formatMonthTitle(month)}</h2>
          <button
            type="button"
            className="view-all-btn"
            onClick={() => setShowFullMonth((p) => !p)}
          >
            {showFullMonth ? "Hide month" : "Full month"}
          </button>
        </div>

        {showFullMonth ? (
          <div className="card" style={{ padding: 12 }}>
            <div className="cal-header">
              <button
                type="button"
                className="btn btn-outline btn-sm"
                style={{ width: "auto" }}
                onClick={() => goMonth(shiftMonth(month, -1))}
              >
                ◀ Prev
              </button>
              <button
                type="button"
                className="btn btn-outline btn-sm"
                style={{ width: "auto" }}
                onClick={() => {
                  setMonth(getCurrentMonthYYYYMM());
                  setSelectedDate(todayISO);
                }}
              >
                Today
              </button>
              <button
                type="button"
                className="btn btn-outline btn-sm"
                style={{ width: "auto" }}
                onClick={() => goMonth(shiftMonth(month, 1))}
              >
                Next ▶
              </button>
            </div>

            <div className="cal-weekdays">
              {WEEKDAYS.map((w) => (
                <div key={w} className="cal-weekday">
                  {w}
                </div>
              ))}
            </div>

            {loading ? (
              <div className="center-state">Loading calendar...</div>
            ) : error ? (
              <div className="alert-error" style={{ marginBottom: 0 }}>
                <div>{error}</div>
                <button
                  type="button"
                  className="btn btn-outline btn-sm"
                  style={{ marginTop: 10 }}
                  onClick={() => void loadMonth()}
                >
                  Retry
                </button>
              </div>
            ) : (
              <div className="cal-grid">
                {cells.map((cell, idx) => {
                  if (!cell.day) {
                    return <div key={`empty-${idx}`} className="cal-day" />;
                  }
                  const marker = calData?.marked_dates?.[cell.iso];
                  const isSelected = selectedDate === cell.iso;
                  const isToday = todayISO === cell.iso;
                  const hasActive = marker?.statuses?.some(
                    (s) => s !== "Cancelled"
                  );

                  return (
                    <button
                      key={cell.iso}
                      type="button"
                      className={`cal-day ${isToday ? "today" : ""} ${
                        isSelected ? "selected" : ""
                      }`}
                      onClick={() => setSelectedDate(cell.iso)}
                    >
                      <span className="cal-day-num">{cell.day}</span>
                      {marker ? (
                        <span
                          className="cal-dot"
                          style={
                            !isSelected
                              ? {
                                  background: hasActive
                                    ? "var(--coral)"
                                    : "var(--text-muted)",
                                }
                              : undefined
                          }
                        >
                          {marker.count}
                        </span>
                      ) : null}
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        ) : null}

        <div className="section-head">
          <div>
            <h2 className="section-title">{formatDate(selectedDate)}</h2>
            <div style={{ fontSize: 13, color: "var(--text-sec)" }}>
              {selectedBookings.length} booking
              {selectedBookings.length === 1 ? "" : "s"}
            </div>
          </div>

          <button
            type="button"
            className="btn btn-primary btn-sm"
            style={{ width: "auto" }}
            onClick={() => navigate(`/bookings/new?date=${selectedDate}`)}
          >
            + Add Event
          </button>
        </div>

        {selectedBookings.length === 0 ? (
          <div className="card center-state" style={{ padding: 24 }}>
            No events booked on {formatDate(selectedDate)}.
          </div>
        ) : (
          selectedBookings.map((b) => (
            <BookingCard
              key={b.id}
              booking={b}
              onBookingUpdated={() => void loadMonth()}
            />
          ))
        )}
      </main>
    </div>
  );
}
