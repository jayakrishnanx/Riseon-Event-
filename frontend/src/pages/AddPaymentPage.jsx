import React, { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  api,
  getCachedData,
  patchBookingInCache,
  setCachedData,
} from "../api/client";
import { DateInput } from "../components/DateInput";
import { formatINR, getTodayISO, isValidISODate } from "../utils/format";

const METHODS = ["Cash", "UPI", "Bank"];

function findCachedBookingForPayment(id) {
  const full = getCachedData(`booking:${id}`);
  if (full) return full;
  const numId = Number(id);
  const list = getCachedData("bookings:||");
  if (Array.isArray(list)) {
    const match = list.find((item) => item.id === numId);
    if (match) return match;
  }
  const dash = getCachedData("dashboard");
  if (Array.isArray(dash?.upcoming_bookings)) {
    const match = dash.upcoming_bookings.find((item) => item.id === numId);
    if (match) return match;
  }
  return null;
}

export function AddPaymentPage() {
  const { id } = useParams();
  const navigate = useNavigate();

  const initialBooking = findCachedBookingForPayment(id);
  const [booking, setBooking] = useState(initialBooking);
  const [loading, setLoading] = useState(!initialBooking);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [errors, setErrors] = useState({});

  const [amount, setAmount] = useState(
    initialBooking && initialBooking.balance > 0
      ? String(initialBooking.balance)
      : ""
  );
  const [method, setMethod] = useState("Cash");
  const [paidOn, setPaidOn] = useState(getTodayISO());
  const [note, setNote] = useState("");

  useEffect(() => {
    (async () => {
      if (!initialBooking) setLoading(true);
      setError("");
      try {
        const b = await api.getBooking(id);
        setBooking(b);
        setCachedData(`booking:${id}`, b);
        if (b.balance > 0) {
          setAmount((prev) => prev || String(b.balance));
        }
      } catch (err) {
        if (!initialBooking) setError(err.message || "Failed to load booking.");
      } finally {
        setLoading(false);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  const validate = () => {
    const next = {};
    const num = Number(amount);
    if (!amount.trim() || Number.isNaN(num) || num <= 0) {
      next.amount = "Payment amount must be greater than 0.";
    }
    if (!isValidISODate(paidOn)) {
      next.paid_on = "Select a valid payment date.";
    }
    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!validate()) return;
    setSaving(true);
    setError("");
    try {
      const added = await api.addPayment(id, {
        amount: Number(amount),
        method,
        paid_on: paidOn,
        note: note.trim() || null,
      });
      if (booking) {
        const nextPaid = Math.round((Number(booking.paid_amount || 0) + Number(added.amount)) * 100) / 100;
        const nextBal = Math.round(Math.max(Number(booking.total_amount) - nextPaid, 0) * 100) / 100;
        const nextPayments = Array.isArray(booking.payments)
          ? [added, ...booking.payments]
          : [added];
        patchBookingInCache({
          ...booking,
          paid_amount: nextPaid,
          balance: nextBal,
          payments: nextPayments,
        });
      }
      navigate(`/bookings/${id}`, { replace: true });
    } catch (err) {
      setError(err.message || "Could not save payment.");
    } finally {
      setSaving(false);
    }
  };

  const numAmount = Number(amount);
  const previewBalance = booking
    ? Math.round(
        (booking.balance -
          (!Number.isNaN(numAmount) && numAmount > 0 ? numAmount : 0)) *
          100
      ) / 100
    : 0;

  return (
    <div>
      <header className="top-header top-header-narrow">
        <div className="top-header-left">
          <button
            type="button"
            className="back-btn"
            onClick={() => navigate(`/bookings/${id}`)}
          >
            ← Back
          </button>
          <h1 className="top-header-title">Add Payment</h1>
        </div>
      </header>

      <main className="page-body page-body-narrow">
        {loading ? (
          <div className="center-state">Loading booking...</div>
        ) : error && !booking ? (
          <div className="alert-error">{error}</div>
        ) : booking ? (
          <>
            <div className="card">
              <div className="booking-no" style={{ marginBottom: 8 }}>
                {booking.booking_no} • {booking.customer_name}
              </div>
              <div className="two-col">
                <div>
                  <div className="money-label">Current Balance</div>
                  <div
                    className="money-val"
                    style={{
                      fontSize: 22,
                      color:
                        booking.balance > 0 ? "var(--red)" : "var(--green)",
                    }}
                  >
                    {formatINR(booking.balance)}
                  </div>
                </div>
                <div style={{ textAlign: "right" }}>
                  <div className="money-label">After Payment</div>
                  <div
                    className="money-val"
                    style={{
                      fontSize: 22,
                      color:
                        previewBalance > 0 ? "var(--amber)" : "var(--green)",
                    }}
                  >
                    {formatINR(previewBalance)}
                  </div>
                </div>
              </div>

              {booking.balance > 0 ? (
                <button
                  type="button"
                  className="btn btn-outline btn-sm"
                  style={{ marginTop: 12 }}
                  onClick={() => setAmount(String(booking.balance))}
                >
                  Fill Full Balance ({formatINR(booking.balance)})
                </button>
              ) : null}
            </div>

            <form className="card" onSubmit={handleSubmit}>
              {error ? <div className="alert-error">{error}</div> : null}

              <div className="field">
                <label className="field-label">
                  Amount Received (₹) <span className="field-req">*</span>
                </label>
                <input
                  className={`input ${errors.amount ? "input-error" : ""}`}
                  type="number"
                  min="1"
                  step="any"
                  value={amount}
                  onChange={(e) => setAmount(e.target.value)}
                />
                {errors.amount ? (
                  <div className="error-msg">{errors.amount}</div>
                ) : null}
              </div>

              <div className="field">
                <label className="field-label">
                  Payment Method <span className="field-req">*</span>
                </label>
                <div className="chips" style={{ marginBottom: 0 }}>
                  {METHODS.map((m) => (
                    <button
                      key={m}
                      type="button"
                      className={`chip ${method === m ? "active" : ""}`}
                      onClick={() => setMethod(m)}
                    >
                      {m}
                    </button>
                  ))}
                </div>
              </div>

              <div className="field">
                <label className="field-label">
                  Payment Date <span className="field-req">*</span>
                </label>
                <DateInput
                  className={`input ${errors.paid_on ? "input-error" : ""}`}
                  value={paidOn}
                  onChange={(e) => setPaidOn(e.target.value)}
                />
                {errors.paid_on ? (
                  <div className="error-msg">{errors.paid_on}</div>
                ) : null}
              </div>

              <div className="field">
                <label className="field-label">Note</label>
                <input
                  className="input"
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                />
              </div>

              <button
                className="btn btn-green"
                type="submit"
                disabled={saving}
              >
                {saving ? "Saving..." : "Save Payment"}
              </button>
            </form>
          </>
        ) : null}
      </main>
    </div>
  );
}
