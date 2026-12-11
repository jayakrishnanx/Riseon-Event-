import React, { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, getCachedAge, getCachedData, setCachedData } from "../api/client";
import { BookingCard } from "../components/BookingCard";
import { useAuth } from "../context/AuthContext";
import { formatINR } from "../utils/format";

function getTimeGreeting() {
  const hr = new Date().getHours();
  if (hr < 12) return "Morning";
  if (hr < 17) return "Afternoon";
  return "Evening";
}

export function DashboardPage() {
  const navigate = useNavigate();
  const { username } = useAuth();
  const [data, setData] = useState(() => getCachedData("dashboard"));
  const [loading, setLoading] = useState(() => !getCachedData("dashboard"));
  const [error, setError] = useState("");

  const loadDashboard = useCallback(async (force = false) => {
    const cached = getCachedData("dashboard");
    if (!force && cached && getCachedAge("dashboard") < 5000) {
      setData(cached);
      setLoading(false);
      return;
    }
    if (!cached) setLoading(true);
    setError("");
    try {
      const res = await api.getDashboard();
      setData(res);
      setCachedData("dashboard", res);
    } catch (err) {
      if (!cached) setError(err.message || "Failed to load dashboard.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  const ownerLabel = username || "Owner";
  const initial = ownerLabel.slice(0, 1).toUpperCase();

  return (
    <div>
      <header className="top-header">
        <button
          type="button"
          className="icon-circle-btn"
          aria-label="All bookings"
          onClick={() => navigate("/bookings")}
        >
          <svg width="18" height="18" viewBox="0 0 18 18" fill="currentColor">
            <circle cx="5" cy="5" r="1.7" />
            <circle cx="13" cy="5" r="1.7" />
            <circle cx="5" cy="13" r="1.7" />
            <circle cx="13" cy="13" r="1.7" />
          </svg>
        </button>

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
        <div className="hero-greeting">
          <h1 className="hero-title">{getTimeGreeting()}</h1>
          <div className="hero-name">{ownerLabel}</div>
          <p className="hero-sub">
            Riseon Event Planners • Private booking diary.
          </p>
        </div>

        {error ? (
          <div className="alert-error">
            <div>{error}</div>
            <button
              type="button"
              className="btn btn-outline btn-sm"
              style={{ marginTop: 10 }}
              onClick={() => void loadDashboard(true)}
            >
              Try Again
            </button>
          </div>
        ) : null}

        {loading ? (
          <div className="center-state">Loading dashboard...</div>
        ) : data ? (
          <>
            <div className="hero-cards-row">
              <div
                className="gradient-card gradient-indigo"
                onClick={() => navigate("/bookings")}
                role="button"
                tabIndex={0}
              >
                <div>
                  <div className="grad-card-top">
                    <span>This Month</span>
                    <span>••</span>
                  </div>
                  <div className="grad-card-val">{data.month_bookings_count}</div>
                </div>
                <div className="grad-card-sub">
                  Bookings in {data.month_label.split(" ")[0]}
                </div>
                <div className="grad-decor" />
                <div className="grad-decor-2" />
              </div>

              <div
                className="gradient-card gradient-coral"
                onClick={() => navigate("/bookings")}
                role="button"
                tabIndex={0}
              >
                <div>
                  <div className="grad-card-top">
                    <span>Month Total</span>
                    <span>••</span>
                  </div>
                  <div className="grad-card-val" style={{ fontSize: 23 }}>
                    {formatINR(data.month_total_amount)}
                  </div>
                </div>
                <div className="grad-card-sub">
                  Collected {formatINR(data.month_paid_amount)}
                </div>
                <div className="grad-decor" />
                <div className="grad-decor-2" />
              </div>

              <div
                className="gradient-card gradient-amber"
                onClick={() => navigate("/bookings")}
                role="button"
                tabIndex={0}
              >
                <div>
                  <div className="grad-card-top">
                    <span>Pending</span>
                    <span>••</span>
                  </div>
                  <div className="grad-card-val" style={{ fontSize: 23 }}>
                    {formatINR(data.month_balance)}
                  </div>
                </div>
                <div className="grad-card-sub">This month balance</div>
                <div className="grad-decor" />
                <div className="grad-decor-2" />
              </div>

              <div
                className="gradient-card gradient-green"
                onClick={() => navigate("/bookings")}
                role="button"
                tabIndex={0}
              >
                <div>
                  <div className="grad-card-top">
                    <span>All Active</span>
                    <span>••</span>
                  </div>
                  <div className="grad-card-val">{data.overall_bookings_count}</div>
                </div>
                <div className="grad-card-sub">
                  {formatINR(data.overall_total_amount)} total
                </div>
                <div className="grad-decor" />
                <div className="grad-decor-2" />
              </div>
            </div>

            <div className="section-head">
              <h2 className="section-title">Quick Overview</h2>
              <button
                type="button"
                className="view-all-btn"
                onClick={() => navigate("/bookings/new")}
              >
                + New Booking
              </button>
            </div>

            <div className="cat-grid">
              <button
                type="button"
                className="cat-tile"
                onClick={() => navigate("/bookings")}
              >
                <span
                  className="cat-icon"
                  style={{ background: "var(--coral-soft)", color: "var(--coral)" }}
                >
                  📒
                </span>
                <span className="cat-label">All Bookings</span>
                <span className="cat-val">{data.overall_bookings_count}</span>
                <span className="cat-bar">
                  <span style={{ width: "72%", background: "var(--coral)" }} />
                </span>
              </button>

              <button
                type="button"
                className="cat-tile"
                onClick={() => navigate("/quotations")}
              >
                <span
                  className="cat-icon"
                  style={{ background: "var(--indigo-soft)", color: "var(--indigo)" }}
                >
                  📄
                </span>
                <span className="cat-label">Quotations</span>
                <span className="cat-val">Create PDF</span>
                <span className="cat-bar">
                  <span style={{ width: "78%", background: "var(--indigo)" }} />
                </span>
              </button>

              <button
                type="button"
                className="cat-tile"
                onClick={() => navigate("/bookings")}
              >
                <span
                  className="cat-icon"
                  style={{ background: "var(--amber-soft)", color: "#d97706" }}
                >
                  💰
                </span>
                <span className="cat-label">Due Balance</span>
                <span className="cat-val">{formatINR(data.overall_balance)}</span>
                <span className="cat-bar">
                  <span style={{ width: "58%", background: "var(--amber)" }} />
                </span>
              </button>
            </div>

            <div className="section-head">
              <h2 className="section-title">Upcoming Event</h2>
              <button
                type="button"
                className="view-all-btn"
                onClick={() => navigate("/bookings")}
              >
                View all
              </button>
            </div>

            {data.upcoming_bookings.length === 0 ? (
              <div className="card center-state" style={{ padding: 24 }}>
                <div style={{ marginBottom: 12 }}>
                  No upcoming confirmed bookings yet.
                </div>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => navigate("/bookings/new")}
                >
                  + Add First Booking
                </button>
              </div>
            ) : (
              data.upcoming_bookings.map((b) => (
                <BookingCard
                  key={b.id}
                  booking={b}
                  onBookingUpdated={() => void loadDashboard()}
                />
              ))
            )}
          </>
        ) : null}
      </main>
    </div>
  );
}
