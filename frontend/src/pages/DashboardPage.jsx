import React, { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  api,
  getCachedAge,
  getCachedData,
  setCachedData,
  syncDailyBackupIfDue,
} from "../api/client";
import { BookingCard } from "../components/BookingCard";
import { useAuth } from "../context/AuthContext";
import { formatINR } from "../utils/format";

function getTimeGreeting() {
  const hr = new Date().getHours();
  if (hr >= 5 && hr < 12) return "Morning";
  if (hr >= 12 && hr < 17) return "Afternoon";
  if (hr >= 17 && hr < 21) return "Evening";
  return "Night";
}

export function DashboardPage() {
  const navigate = useNavigate();
  const { username } = useAuth();
  const [data, setData] = useState(() => getCachedData("dashboard"));
  const [loading, setLoading] = useState(() => !getCachedData("dashboard"));
  const [error, setError] = useState("");
  const [greeting, setGreeting] = useState(() => getTimeGreeting());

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
      if (!getCachedData("bookings:||") || getCachedAge("bookings:||") > 60000) {
        void api
          .listBookings()
          .then((list) => setCachedData("bookings:||", list))
          .catch(() => {});
      }
      syncDailyBackupIfDue();
    } catch (err) {
      if (!cached) setError(err.message || "Failed to load dashboard.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  useEffect(() => {
    const timer = setInterval(() => {
      setGreeting(getTimeGreeting());
    }, 60000);
    return () => clearInterval(timer);
  }, []);

  const ownerLabel = username || "Owner";

  return (
    <div>
      <main
        className="page-body"
        style={{ paddingTop: "calc(18px + var(--safe-top))" }}
      >
        <div className="hero-greeting">
          <h1 className="hero-title">{greeting}</h1>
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
              <div className="cards-grid">
                {data.upcoming_bookings.map((b) => (
                  <BookingCard
                    key={b.id}
                    booking={b}
                    onBookingUpdated={(updated, isOptimistic) => {
                      if (updated) {
                        setData((prev) => {
                          if (!prev) return prev;
                          const prevBooking = prev.upcoming_bookings.find(
                            (item) => item.id === updated.id
                          );
                          let nextMonthTotal = prev.month_total_amount;
                          let nextMonthPaid = prev.month_paid_amount;
                          let nextMonthBalance = prev.month_balance;
                          if (
                            isOptimistic &&
                            prevBooking &&
                            updated.status === "Completed" &&
                            prevBooking.status !== "Completed" &&
                            prevBooking.event_date?.startsWith(prev.current_month)
                          ) {
                            const totalAmt = Number(prevBooking.total_amount || 0);
                            const pendingAmt = Math.max(0, Number(prevBooking.balance || 0));
                            nextMonthTotal = Math.round((nextMonthTotal + totalAmt) * 100) / 100;
                            nextMonthPaid = Math.round((nextMonthPaid + pendingAmt) * 100) / 100;
                            nextMonthBalance = Math.max(
                              0,
                              Math.round((nextMonthBalance - pendingAmt) * 100) / 100
                            );
                          }
                          const next = {
                            ...prev,
                            month_total_amount: nextMonthTotal,
                            month_paid_amount: nextMonthPaid,
                            month_balance: nextMonthBalance,
                            upcoming_bookings: prev.upcoming_bookings
                              .map((item) =>
                                item.id === updated.id
                                  ? { ...item, ...updated }
                                  : item
                              )
                              .filter(
                                (item) =>
                                  item.status !== "Cancelled" &&
                                  item.status !== "Completed"
                              ),
                          };
                          setCachedData("dashboard", next);
                          return next;
                        });
                      }
                      if (!isOptimistic) void loadDashboard(true);
                    }}
                  />
                ))}
              </div>
            )}
          </>
        ) : null}
      </main>
    </div>
  );
}
