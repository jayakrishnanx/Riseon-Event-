import React, { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, patchBookingInCache } from "../api/client";
import { ConfirmModal } from "./ConfirmModal";
import { formatDate, formatINR, formatTime } from "../utils/format";

function getInitials(name) {
  const parts = (name || "?").trim().split(/\s+/);
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
}

const SWIPE_THRESHOLD = 78;
const MAX_SWIPE = 126;

export function BookingCard({ booking, onBookingUpdated }) {
  const navigate = useNavigate();
  const isUnpaid = booking.balance > 0;
  const canSwipeComplete = booking.status === "Confirmed";

  const [offsetX, setOffsetX] = useState(0);
  const [dragging, setDragging] = useState(false);
  const [completing, setCompleting] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);

  const startRef = useRef({ x: 0, y: 0, active: false, locked: null });
  const didSwipeRef = useRef(false);

  const markCompleted = async () => {
    if (completing) return;
    setCompleting(true);
    const totalAmt = Number(booking.total_amount || 0);
    const paidAmt = Math.max(Number(booking.paid_amount || 0), totalAmt);
    const optimistic = {
      ...booking,
      status: "Completed",
      paid_amount: paidAmt,
      balance: 0,
    };
    patchBookingInCache(optimistic);
    setOffsetX(0);
    if (onBookingUpdated) {
      onBookingUpdated(optimistic, true);
    }
    try {
      const updated = await api.updateBooking(booking.id, {
        status: "Completed",
        settle_balance: true,
      });
      patchBookingInCache(updated);
      if (onBookingUpdated) {
        onBookingUpdated(updated, false);
      }
    } catch {
      patchBookingInCache(booking);
      if (onBookingUpdated) {
        onBookingUpdated(booking, false);
      }
    } finally {
      setCompleting(false);
    }
  };

  const beginDrag = (clientX, clientY) => {
    if (completing) return;
    startRef.current = { x: clientX, y: clientY, active: true, locked: null };
    didSwipeRef.current = false;
    setDragging(true);
  };

  const moveDrag = (clientX, clientY) => {
    const st = startRef.current;
    if (!st.active) return;

    const dx = clientX - st.x;
    const dy = clientY - st.y;

    if (st.locked === null) {
      if (Math.abs(dx) < 8 && Math.abs(dy) < 8) return;
      if (Math.abs(dy) > Math.abs(dx)) {
        st.active = false;
        setDragging(false);
        setOffsetX(0);
        return;
      }
      st.locked = "x";
    }

    if (st.locked === "x") {
      if (Math.abs(dx) > 8) didSwipeRef.current = true;
      const minX = canSwipeComplete ? -MAX_SWIPE : 0;
      const clamped = Math.max(minX, Math.min(MAX_SWIPE, dx));
      setOffsetX(clamped);
    }
  };

  const endDrag = () => {
    if (!startRef.current.active) return;
    startRef.current.active = false;
    setDragging(false);

    if (canSwipeComplete && offsetX <= -SWIPE_THRESHOLD) {
      setOffsetX(0);
      setConfirmOpen(true);
    } else if (offsetX >= SWIPE_THRESHOLD) {
      setOffsetX(0);
      navigate(`/bookings/${booking.id}/edit`, { state: { booking } });
    } else {
      setOffsetX(0);
    }
  };

  const handleCardClick = () => {
    if (didSwipeRef.current) {
      didSwipeRef.current = false;
      return;
    }
    navigate(`/bookings/${booking.id}`, { state: { summary: booking } });
  };

  return (
    <>
      <div className="swipe-wrap">
      {offsetX < 0 && canSwipeComplete ? (
        <div className="swipe-bg" aria-hidden="true">
          <span>{completing ? "Marking..." : "✓ Complete"}</span>
        </div>
      ) : offsetX > 0 ? (
        <div className="swipe-bg swipe-bg-edit" aria-hidden="true">
          <span>✏️ Edit</span>
        </div>
      ) : null}

      <div
        className="card card-clickable swipe-fg"
        style={{
          transform: `translateX(${offsetX}px)`,
          transition: dragging ? "none" : "transform 0.22s ease",
        }}
        onClick={handleCardClick}
        onTouchStart={(e) => {
          const t = e.touches[0];
          beginDrag(t.clientX, t.clientY);
        }}
        onTouchMove={(e) => {
          const t = e.touches[0];
          moveDrag(t.clientX, t.clientY);
        }}
        onTouchEnd={endDrag}
        onTouchCancel={endDrag}
        onMouseDown={(e) => {
          if (e.button === 0) beginDrag(e.clientX, e.clientY);
        }}
        onMouseMove={(e) => {
          if (startRef.current.active) moveDrag(e.clientX, e.clientY);
        }}
        onMouseUp={endDrag}
        onMouseLeave={() => {
          if (startRef.current.active) endDrag();
        }}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") handleCardClick();
        }}
      >
        <div className="booking-top">
          <span className="booking-no">{booking.booking_no}</span>
          <span className={`badge badge-${booking.status}`}>
            {booking.status}
          </span>
        </div>

        <div className="booking-card-head">
          <div className="booking-avatar">
            {getInitials(booking.customer_name)}
          </div>
          <div style={{ minWidth: 0, flex: 1 }}>
            <h3 className="customer-name">{booking.customer_name}</h3>
            <p className="customer-phone">
              {formatDate(booking.event_date)} • {booking.location}
            </p>
          </div>
          <a
            href={`tel:${booking.phone}`}
            className="call-circle"
            aria-label={`Call ${booking.customer_name}`}
            onClick={(e) => e.stopPropagation()}
            onMouseDown={(e) => e.stopPropagation()}
            onTouchStart={(e) => e.stopPropagation()}
          >
            📞
          </a>
        </div>

        <div className="pill-row">
          <span className="soft-pill">
            {formatTime(booking.start_time)} – {formatTime(booking.end_time)}
          </span>
          <span className="soft-pill soft-pill-blue">
            {formatINR(booking.total_amount)}
          </span>
        </div>

        <div
          style={{
            fontSize: 13,
            color: "var(--text-sec)",
            marginBottom: 10,
            whiteSpace: "nowrap",
            overflow: "hidden",
            textOverflow: "ellipsis",
          }}
        >
          🎵 {booking.services}
        </div>

        <div className="money-bar">
          <div>
            <div className="money-label">Total</div>
            <div className="money-val">{formatINR(booking.total_amount)}</div>
          </div>
          <div>
            <div className="money-label">Paid</div>
            <div className="money-val" style={{ color: "var(--green)" }}>
              {formatINR(booking.paid_amount)}
            </div>
          </div>
          <div
            className={`balance-pill ${
              isUnpaid ? "balance-unpaid" : "balance-paid"
            }`}
          >
            <div className="money-label">Balance</div>
            <div className="money-val">{formatINR(booking.balance)}</div>
          </div>
        </div>

        <div
          style={{
            marginTop: 8,
            fontSize: 11,
            fontWeight: 600,
            color: "var(--text-muted)",
            display: "flex",
            justifyContent: "space-between",
            gap: 8,
          }}
        >
          <span>Swipe right to Edit →</span>
          {canSwipeComplete ? <span>← Swipe left to Complete</span> : null}
        </div>
      </div>
    </div>

      <ConfirmModal
        open={confirmOpen}
        title="Complete Event?"
        message={
          booking.balance > 0
            ? `Mark ${booking.booking_no} (${booking.customer_name}) as Completed?\n\nEvent total (${formatINR(booking.total_amount)}) will be added to Month Total and pending balance (${formatINR(booking.balance)}) will be settled.`
            : `Mark ${booking.booking_no} (${booking.customer_name}) as Completed?\n\nEvent total (${formatINR(booking.total_amount)}) will be added to Month Total.`
        }
        confirmLabel="Yes, Complete"
        confirmVariant="btn-green"
        onCancel={() => {
          setConfirmOpen(false);
          setOffsetX(0);
        }}
        onConfirm={() => {
          setConfirmOpen(false);
          void markCompleted();
        }}
      />
    </>
  );
}
