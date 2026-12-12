import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, getCachedAge, getCachedData, setCachedData } from "../api/client";
import { BookingCard } from "../components/BookingCard";
import { DateInput } from "../components/DateInput";

const STATUS_OPTIONS = ["Confirmed", "Completed", "Cancelled", ""];

export function BookingListPage() {
  const navigate = useNavigate();
  const [search, setSearch] = useState("");
  const [dateFilter, setDateFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("Confirmed");
  const [allBookings, setAllBookings] = useState(
    () => getCachedData("bookings:||") || []
  );
  const [loading, setLoading] = useState(() => !getCachedData("bookings:||"));
  const [error, setError] = useState("");

  const loadBookings = useCallback(async (force = false) => {
    const cached = getCachedData("bookings:||");
    if (cached) {
      setAllBookings(cached);
      setLoading(false);
      if (!force && getCachedAge("bookings:||") < 10000) {
        return;
      }
    } else {
      setLoading(true);
    }
    setError("");
    try {
      const data = await api.listBookings();
      setAllBookings(data);
      setCachedData("bookings:||", data);
    } catch (err) {
      if (!cached) setError(err.message || "Failed to load bookings.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadBookings();
  }, [loadBookings]);

  const bookings = useMemo(() => {
    let list = allBookings;
    const needle = search.trim().toLowerCase();
    if (needle) {
      list = list.filter(
        (b) =>
          (b.customer_name || "").toLowerCase().includes(needle) ||
          (b.phone || "").toLowerCase().includes(needle) ||
          (b.booking_no || "").toLowerCase().includes(needle) ||
          (b.location || "").toLowerCase().includes(needle)
      );
    }
    if (dateFilter) {
      list = list.filter((b) => b.event_date === dateFilter);
    }
    if (statusFilter) {
      list = list.filter((b) => b.status === statusFilter);
    }
    return list;
  }, [allBookings, dateFilter, search, statusFilter]);

  return (
    <div>
      <header className="top-header">
        <h1 className="top-header-title">Bookings</h1>
      </header>

      <main className="page-body">
        <div className="card filter-toolbar" style={{ padding: 12 }}>
          <div className="filter-inputs-row">
            <div className="mini-row filter-search-box">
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

            <div className="mini-row filter-date-box">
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
          <div className="cards-grid">
            {bookings.map((b) => (
              <BookingCard
                key={b.id}
                booking={b}
                onBookingUpdated={(updated) => {
                  if (updated) {
                    setAllBookings((prev) =>
                      prev.map((item) =>
                        item.id === updated.id ? { ...item, ...updated } : item
                      )
                    );
                  }
                }}
              />
            ))}
          </div>
        )}
      </main>
    </div>
  );
}
