import React, { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, getCachedData, setCachedData } from "../api/client";
import { BookingCard } from "../components/BookingCard";
import { DateInput } from "../components/DateInput";

const STATUS_OPTIONS = ["", "Confirmed", "Completed", "Cancelled"];

export function BookingListPage() {
  const navigate = useNavigate();
  const [search, setSearch] = useState("");
  const [dateFilter, setDateFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const cacheKey = `bookings:${search}|${dateFilter}|${statusFilter}`;
  const [bookings, setBookings] = useState(() => getCachedData("bookings:||") || []);
  const [loading, setLoading] = useState(() => !getCachedData("bookings:||"));
  const [error, setError] = useState("");

  const loadBookings = useCallback(async () => {
    const cached = getCachedData(cacheKey);
    if (cached) {
      setBookings(cached);
      setLoading(false);
    } else {
      setLoading(true);
    }
    setError("");
    try {
      const data = await api.listBookings({
        q: search,
        date: dateFilter,
        status: statusFilter,
      });
      setBookings(data);
      setCachedData(cacheKey, data);
    } catch (err) {
      if (!cached) setError(err.message || "Failed to load bookings.");
    } finally {
      setLoading(false);
    }
  }, [cacheKey, search, dateFilter, statusFilter]);

  useEffect(() => {
    if (!search) {
      void loadBookings();
      return undefined;
    }
    const timer = setTimeout(() => {
      void loadBookings();
    }, 150);
    return () => clearTimeout(timer);
  }, [loadBookings, search]);

  return (
    <div>
      <header className="top-header">
        <h1 className="top-header-title">Bookings</h1>
      </header>

      <main className="page-body">
        <div className="card" style={{ padding: 12 }}>
          <div className="mini-row">
            <input
              className="input"
              type="search"
              placeholder="Search customer, phone or venue..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            {search ? (
              <button
                type="button"
                className="btn btn-outline btn-sm"
                style={{ width: "auto" }}
                onClick={() => setSearch("")}
              >
                Clear
              </button>
            ) : null}
          </div>

          <div className="mini-row">
            <DateInput
              value={dateFilter}
              onChange={(e) => setDateFilter(e.target.value)}
              aria-label="Filter by date"
            />
            {dateFilter ? (
              <button
                type="button"
                className="btn btn-outline btn-sm"
                style={{ width: "auto" }}
                onClick={() => setDateFilter("")}
              >
                All Dates
              </button>
            ) : null}
          </div>

          <div className="chips" style={{ marginBottom: 0 }}>
            {STATUS_OPTIONS.map((st) => (
              <button
                key={st || "All"}
                type="button"
                className={`chip ${statusFilter === st ? "active" : ""}`}
                onClick={() => setStatusFilter(st)}
              >
                {st || "All"}
              </button>
            ))}
          </div>
        </div>

        {error ? (
          <div className="alert-error">
            <div>{error}</div>
            <button
              type="button"
              className="btn btn-outline btn-sm"
              style={{ marginTop: 10 }}
              onClick={() => void loadBookings()}
            >
              Try Again
            </button>
          </div>
        ) : null}

        {loading ? (
          <div className="center-state">Loading bookings...</div>
        ) : bookings.length === 0 ? (
          <div className="card center-state">
            <div style={{ fontWeight: 800, fontSize: 19, marginBottom: 6 }}>
              No Bookings Found
            </div>
            <div style={{ marginBottom: 14 }}>
              Tap <strong>+ New</strong> or <strong>Add</strong> below to record
              a phone booking.
            </div>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => navigate("/bookings/new")}
            >
              + Add Booking
            </button>
          </div>
        ) : (
          bookings.map((b) => (
            <BookingCard
              key={b.id}
              booking={b}
              onBookingUpdated={() => void loadBookings()}
            />
          ))
        )}
      </main>
    </div>
  );
}
