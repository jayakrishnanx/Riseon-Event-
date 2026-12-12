import React, { useCallback, useEffect, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import {
  api,
  getCachedAge,
  getCachedData,
  patchBookingInCache,
  removeBookingFromCache,
  setCachedData,
} from "../api/client";
import { ConfirmModal } from "../components/ConfirmModal";
import { formatDate, formatINR, formatTime } from "../utils/format";
import { shareOrDownloadPdf, triggerBlobDownload } from "../utils/pdfShare";
import { openWhatsAppConfirmation } from "../utils/whatsapp";

function findCachedBooking(bookingId, locationState) {
  if (locationState?.booking) return locationState.booking;
  const cachedFull = getCachedData(`booking:${bookingId}`);
  if (cachedFull) return cachedFull;
  if (locationState?.summary) return locationState.summary;

  const numId = Number(bookingId);
  const cachedList = getCachedData("bookings:||");
  if (Array.isArray(cachedList)) {
    const match = cachedList.find((item) => item.id === numId);
    if (match) return match;
  }
  const cachedDash = getCachedData("dashboard");
  if (Array.isArray(cachedDash?.upcoming_bookings)) {
    const match = cachedDash.upcoming_bookings.find((item) => item.id === numId);
    if (match) return match;
  }
  return null;
}

export function BookingDetailPage() {
  const { id } = useParams();
  const location = useLocation();
  const navigate = useNavigate();

  const initialBooking = findCachedBooking(id, location.state);
  const initialAgreements = getCachedData(`agreements:${id}`) || [];
  const isJustCreated = Boolean(location.state?.isNew && location.state?.booking);
  const [waBanner, setWaBanner] = useState(() => {
    if (location.state?.whatsappAutoSent) {
      return "✓ Booking confirmation was automatically sent on WhatsApp.";
    }
    if (location.state?.whatsappAutoOpened) {
      return "✓ WhatsApp opened with the event confirmation message ready to send.";
    }
    return "";
  });

  const [booking, setBooking] = useState(initialBooking);
  const [agreements, setAgreements] = useState(initialAgreements);
  const [loading, setLoading] = useState(!initialBooking);
  const [detailsFetching, setDetailsFetching] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const [confirmAction, setConfirmAction] = useState(null); // "cancel" | "delete" | { type: "delete_payment", payment }
  const [whatsappPromptOpen, setWhatsappPromptOpen] = useState(() =>
    Boolean(
      location.state?.whatsappNeedsTap && initialBooking?.status !== "Cancelled"
    )
  );

  const loadData = useCallback(
    async (force = false) => {
      const existing = findCachedBooking(id, location.state);
      if (
        !force &&
        getCachedData(`booking:${id}`) &&
        getCachedAge(`booking:${id}`) < 10000
      ) {
        setLoading(false);
        return;
      }
      if (!existing) {
        setLoading(true);
      }
      setDetailsFetching(true);
      setError("");
      try {
        const full = await api.getBookingDetails(id);
        const { agreements: ags = [], ...bookingDetail } = full;
        setBooking(bookingDetail);
        setAgreements(ags);
        setCachedData(`booking:${id}`, bookingDetail);
        setCachedData(`agreements:${id}`, ags);
      } catch (err) {
        if (!existing) {
          setError(err.message || "Failed to load booking.");
        }
      } finally {
        setLoading(false);
        setDetailsFetching(false);
      }
    },
    [id, location.state]
  );

  useEffect(() => {
    if (isJustCreated) {
      setLoading(false);
      return;
    }
    void loadData();
  }, [isJustCreated, loadData]);

  const handleSendWhatsApp = () => {
    if (!booking) return;
    setWhatsappPromptOpen(false);
    if (location.state?.isNew) {
      navigate(location.pathname, { replace: true, state: { booking } });
    }
    const outcome = openWhatsAppConfirmation(booking);
    if (outcome === "invalid") {
      setError("Client phone number is invalid for WhatsApp.");
    } else if (outcome === "opened") {
      setWaBanner("WhatsApp opened with the event confirmation message.");
    }
  };

  const handleDismissWhatsApp = () => {
    setWhatsappPromptOpen(false);
    if (location.state?.isNew) {
      navigate(location.pathname, { replace: true, state: { booking } });
    }
  };

  const handleConfirmAction = async () => {
    if (!booking) return;
    const action = confirmAction;
    setConfirmAction(null);
    setBusy(true);
    try {
      if (action === "cancel") {
        const updated = await api.updateBooking(booking.id, {
          status: "Cancelled",
        });
        setBooking(updated);
        patchBookingInCache(updated);
      } else if (action === "delete") {
        await api.deleteBooking(booking.id);
        removeBookingFromCache(booking.id);
        navigate("/bookings", { replace: true });
      } else if (action?.type === "delete_payment") {
        await api.deletePayment(action.payment.id);
        await loadData(true);
      }
    } catch (err) {
      setError(err.message || "Action failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <header className="top-header top-header-desktop-wide">
        <div className="top-header-left">
          <button
            type="button"
            className="back-btn"
            onClick={() => navigate("/bookings")}
          >
            ← Bookings
          </button>
          <h1 className="top-header-title">
            {booking ? booking.booking_no : "Booking Details"}
          </h1>
        </div>
      </header>

      <main className="page-body page-body-desktop-wide">
        {loading ? (
          <div className="center-state">Loading booking details...</div>
        ) : error ? (
          <div className="alert-error">
            <div>{error}</div>
            <button
              type="button"
              className="btn btn-outline btn-sm"
              style={{ marginTop: 10 }}
              onClick={() => void loadData()}
            >
              Retry
            </button>
          </div>
        ) : booking ? (
          <>
            {waBanner ? (
              <div
                className="alert-info"
                style={{
                  background: "var(--green-soft)",
                  color: "var(--green)",
                  borderColor: "var(--green)",
                  fontWeight: 700,
                }}
              >
                {waBanner}
              </div>
            ) : null}
            <div className="desktop-split-grid">
            <div className="desktop-split-col">
              <div className="card">
              <div className="booking-top">
                <span className="booking-no">{booking.booking_no}</span>
                <span className={`badge badge-${booking.status}`}>
                  {booking.status}
                </span>
              </div>
              <h2 className="customer-name" style={{ fontSize: 23 }}>
                {booking.customer_name}
              </h2>
              <a
                href={`tel:${booking.phone}`}
                style={{
                  display: "inline-block",
                  marginTop: 6,
                  color: "var(--blue)",
                  fontWeight: 700,
                  fontSize: 17,
                }}
              >
                📞 {booking.phone} (Tap to Call)
              </a>
              {booking.status !== "Cancelled" ? (
                <div style={{ marginTop: 12 }}>
                  <button
                    type="button"
                    className="btn btn-green btn-sm"
                    onClick={handleSendWhatsApp}
                  >
                    💬 Send Confirmation on WhatsApp
                  </button>
                </div>
              ) : null}
            </div>

              <div className="card">
                <h3 style={{ margin: "0 0 8px", fontSize: 18, fontWeight: 800 }}>
                  Event Details
                </h3>
                <div className="detail-row">
                  <div className="detail-label">Date</div>
                  <div className="detail-value">{formatDate(booking.event_date)}</div>
                </div>
                <div className="detail-row">
                  <div className="detail-label">Time</div>
                  <div className="detail-value">
                    {formatTime(booking.start_time)} – {formatTime(booking.end_time)}
                  </div>
                </div>
                <div className="detail-row">
                  <div className="detail-label">Location</div>
                  <div className="detail-value">{booking.location}</div>
                </div>
                <div className="detail-row">
                  <div className="detail-label">Services</div>
                  <div className="detail-value">{booking.services}</div>
                </div>
                {booking.light_sound_team_name ? (
                  <div className="detail-row">
                    <div className="detail-label">Light &amp; Sound Team</div>
                    <div className="detail-value">{booking.light_sound_team_name}</div>
                  </div>
                ) : null}
                {booking.dj_artist_name ? (
                  <div className="detail-row">
                    <div className="detail-label">DJ Artist</div>
                    <div className="detail-value">{booking.dj_artist_name}</div>
                  </div>
                ) : null}
                {booking.workers_names ? (
                  <div className="detail-row">
                    <div className="detail-label">Workers</div>
                    <div className="detail-value">{booking.workers_names}</div>
                  </div>
                ) : null}
                {booking.notes ? (
                  <div className="detail-row">
                    <div className="detail-label">Notes</div>
                    <div className="detail-value">{booking.notes}</div>
                  </div>
                ) : null}
              </div>
            </div>

            <div className="desktop-split-col">
              <div className="card">
                <div className="money-bar" style={{ borderTop: "none", paddingTop: 0 }}>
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
                      booking.balance > 0 ? "balance-unpaid" : "balance-paid"
                    }`}
                  >
                    <div className="money-label">Balance</div>
                    <div className="money-val">{formatINR(booking.balance)}</div>
                  </div>
                </div>
              </div>

              <div className="btn-row" style={{ marginBottom: 10 }}>
                <button
                  type="button"
                  className="btn btn-green"
                  onClick={() => navigate(`/bookings/${booking.id}/payment`)}
                >
                  + Add Payment
                </button>
                <button
                  type="button"
                  className="btn btn-navy"
                  onClick={() => navigate(`/bookings/${booking.id}/agreement`)}
                >
                  Generate Agreement
                </button>
              </div>
              <button
                type="button"
                className="btn btn-outline"
                style={{ marginBottom: 12 }}
                onClick={() =>
                  navigate(`/quotations/new?bookingId=${booking.id}`, {
                    state: {
                      fromBooking: true,
                      backTo: `/bookings/${booking.id}`,
                      booking,
                    },
                  })
                }
              >
                📄 Create Quotation for This Event
              </button>

            <div className="card">
              <h3 style={{ margin: "0 0 8px", fontSize: 18, fontWeight: 800 }}>
                Payment History ({(booking.payments || []).length})
              </h3>
              {!Array.isArray(booking.payments) && detailsFetching ? (
                <div style={{ color: "var(--text-muted)" }}>
                  Loading payment history...
                </div>
              ) : (booking.payments || []).length === 0 ? (
                <div style={{ color: "var(--text-muted)" }}>
                  No payments recorded yet.
                </div>
              ) : (
                (booking.payments || []).map((p) => (
                  <div
                    key={p.id}
                    className="detail-row"
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: 10,
                    }}
                  >
                    <div>
                      <div
                        style={{
                          fontSize: 18,
                          fontWeight: 800,
                          color: "var(--green)",
                        }}
                      >
                        {formatINR(p.amount)}
                      </div>
                      <div style={{ fontSize: 15, color: "var(--text-sec)" }}>
                        {p.method} • {formatDate(p.paid_on)}
                      </div>
                      {p.note ? (
                        <div style={{ fontSize: 14, color: "var(--text-muted)" }}>
                          {p.note}
                        </div>
                      ) : null}
                    </div>
                    <button
                      type="button"
                      className="btn btn-danger-outline btn-sm"
                      style={{ width: "auto" }}
                      disabled={busy}
                      onClick={() =>
                        setConfirmAction({ type: "delete_payment", payment: p })
                      }
                    >
                      Delete
                    </button>
                  </div>
                ))
              )}
            </div>

            <div className="card">
              <h3 style={{ margin: "0 0 8px", fontSize: 18, fontWeight: 800 }}>
                Agreement Versions ({agreements.length})
              </h3>
              {detailsFetching && agreements.length === 0 && !getCachedData(`agreements:${id}`) ? (
                <div style={{ color: "var(--text-muted)" }}>
                  Checking agreements...
                </div>
              ) : agreements.length === 0 ? (
                <div style={{ color: "var(--text-muted)" }}>
                  No agreements generated yet. Tap <strong>Generate Agreement</strong> above.
                </div>
              ) : (
                agreements.map((ag) => (
                  <div key={ag.id} className="detail-row">
                    <div style={{ fontWeight: 800, fontSize: 16 }}>
                      Version {ag.version} •{" "}
                      {formatINR(ag.form_data?.total_amount || booking.total_amount)}
                    </div>
                    <div
                      style={{
                        fontSize: 14,
                        color: "var(--text-sec)",
                        marginBottom: 8,
                      }}
                    >
                      {formatDate(ag.created_at.slice(0, 10))}
                    </div>
                    <div className="btn-row">
                      <button
                        type="button"
                        className="btn btn-outline btn-sm"
                        disabled={busy}
                        onClick={async () => {
                          setBusy(true);
                          try {
                            const blob = await api.downloadAgreementBlob(ag.id);
                            triggerBlobDownload(
                              blob,
                              `${booking.booking_no}_Agreement_v${ag.version}.pdf`
                            );
                          } catch (err) {
                            setError(err.message || "Download failed.");
                          } finally {
                            setBusy(false);
                          }
                        }}
                      >
                        Download PDF
                      </button>
                      <button
                        type="button"
                        className="btn btn-green btn-sm"
                        disabled={busy}
                        onClick={async () => {
                          setBusy(true);
                          try {
                            const blob = await api.downloadAgreementBlob(ag.id);
                            await shareOrDownloadPdf(
                              blob,
                              `${booking.booking_no}_Agreement_v${ag.version}.pdf`,
                              `${booking.customer_name} Agreement v${ag.version}`
                            );
                          } catch (err) {
                            setError(err.message || "Share failed.");
                          } finally {
                            setBusy(false);
                          }
                        }}
                      >
                        Share (WhatsApp)
                      </button>
                    </div>
                  </div>
                ))
              )}
            </div>

            <div style={{ display: "grid", gap: 10 }}>
              <button
                type="button"
                className="btn btn-primary"
                disabled={busy}
                onClick={() =>
                  navigate(`/bookings/${booking.id}/edit`, {
                    state: { booking },
                  })
                }
              >
                Edit Booking
              </button>

              {booking.status !== "Cancelled" ? (
                <button
                  type="button"
                  className="btn btn-warn-outline"
                  disabled={busy}
                  onClick={() => setConfirmAction("cancel")}
                >
                  Cancel Booking
                </button>
              ) : null}

              <button
                type="button"
                className="btn btn-danger-outline"
                disabled={busy}
                onClick={() => setConfirmAction("delete")}
              >
                Delete Booking
              </button>
            </div>
            </div>
          </div>
          </>
        ) : null}
      </main>

      <ConfirmModal
        open={whatsappPromptOpen}
        title={`Booking Saved! (${booking?.booking_no || ""})`}
        message={`If ${booking?.customer_name || "the client"} (${booking?.phone || ""}) uses WhatsApp, would you like to send the booking confirmation message now?`}
        confirmLabel="Send on WhatsApp"
        cancelLabel="Not Now"
        confirmVariant="btn-green"
        onCancel={handleDismissWhatsApp}
        onConfirm={handleSendWhatsApp}
      />

      <ConfirmModal
        open={confirmAction !== null}
        title={
          confirmAction === "delete"
            ? "Delete Booking?"
            : confirmAction?.type === "delete_payment"
              ? "Delete Payment?"
              : "Cancel Booking?"
        }
        message={
          confirmAction === "delete"
            ? `Permanently delete ${booking?.booking_no} (${booking?.customer_name}) and all its payments?`
            : confirmAction?.type === "delete_payment"
              ? `Remove payment of ${formatINR(confirmAction.payment.amount)} (${confirmAction.payment.method})? Balance will update automatically.`
              : `Mark ${booking?.booking_no} (${booking?.customer_name}) as Cancelled?`
        }
        confirmLabel={
          confirmAction === "delete" || confirmAction?.type === "delete_payment"
            ? "Delete"
            : "Yes, Cancel"
        }
        confirmVariant={
          confirmAction === "delete" || confirmAction?.type === "delete_payment"
            ? "btn-danger-outline"
            : "btn-warn-outline"
        }
        onCancel={() => setConfirmAction(null)}
        onConfirm={() => void handleConfirmAction()}
      />
    </div>
  );
}
