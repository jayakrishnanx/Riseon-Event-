import React, { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  api,
  getCachedAge,
  getCachedData,
  patchBookingInCache,
  removeBookingFromCache,
  setCachedData,
} from "../api/client";
import { ConfirmModal } from "../components/ConfirmModal";
import { DateInput } from "../components/DateInput";
import {
  formatTime,
  formatTimeInput,
  getTodayISO,
  isValidHHMM,
  isValidISODate,
  isValidPhone,
} from "../utils/format";
import { openWhatsAppConfirmation } from "../utils/whatsapp";

const STATUSES = ["Confirmed", "Completed", "Cancelled"];
const PAYMENT_METHODS = ["Cash", "UPI", "Bank"];

function extractAdvanceInfo(b) {
  if (!b) return { amount: "0", method: "Cash" };
  if (Array.isArray(b.payments)) {
    const ordered = [...b.payments].sort((a, c) => a.id - c.id);
    const advPay =
      ordered.find(
        (p) => (p.note || "").trim().toLowerCase() === "advance payment"
      ) || (ordered.length === 1 ? ordered[0] : null);
    return {
      amount: advPay ? String(advPay.amount) : "0",
      method: advPay?.method || "Cash",
    };
  }
  return {
    amount: b.paid_amount != null ? String(b.paid_amount) : "0",
    method: "Cash",
  };
}

function extractQuotationServices(q) {
  if (!q || !Array.isArray(q.sections)) return "";
  return q.sections
    .flatMap((sec) => (Array.isArray(sec.items) ? sec.items : []))
    .map((item) => String(item || "").trim())
    .filter(Boolean)
    .join(", ");
}

export function BookingFormPage() {
  const { id } = useParams();
  const locationState = useLocation().state;
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const isEdit = Boolean(id);
  const presetDate = searchParams.get("date");
  const quotationIdParam = searchParams.get("quotationId");

  const initialEditBooking = isEdit
    ? locationState?.booking || getCachedData(`booking:${id}`) || null
    : null;
  const [sourceQuotation, setSourceQuotation] = useState(
    !isEdit ? locationState?.quotation || null : null
  );

  const [loading, setLoading] = useState(
    (isEdit && !initialEditBooking) ||
      (!isEdit && Boolean(quotationIdParam) && !locationState?.quotation)
  );
  const [saving, setSaving] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [bookingAction, setBookingAction] = useState(null); // "cancel" | "delete"
  const [bookingNo, setBookingNo] = useState(initialEditBooking?.booking_no || "");
  const [loadError, setLoadError] = useState("");
  const [submitError, setSubmitError] = useState("");
  const [errors, setErrors] = useState({});
  const [cancelConfirmOpen, setCancelConfirmOpen] = useState(false);
  const [conflictWarningText, setConflictWarningText] = useState("");

  const [customerName, setCustomerName] = useState(
    initialEditBooking?.customer_name || sourceQuotation?.to_name || ""
  );
  const [phone, setPhone] = useState(
    initialEditBooking?.phone || sourceQuotation?.phone || ""
  );
  const [eventDate, setEventDate] = useState(
    initialEditBooking?.event_date || presetDate || getTodayISO()
  );
  const [startTime, setStartTime] = useState(
    initialEditBooking ? formatTimeInput(initialEditBooking.start_time) : "18:00"
  );
  const [endTime, setEndTime] = useState(
    initialEditBooking ? formatTimeInput(initialEditBooking.end_time) : "22:00"
  );
  const [location, setLocation] = useState(
    initialEditBooking?.location || sourceQuotation?.venue || ""
  );
  const [services, setServices] = useState(
    initialEditBooking?.services || extractQuotationServices(sourceQuotation)
  );
  const [totalAmount, setTotalAmount] = useState(
    initialEditBooking
      ? String(initialEditBooking.total_amount)
      : sourceQuotation?.total_amount != null
        ? String(sourceQuotation.total_amount)
        : ""
  );
  const initialAdvance = isEdit
    ? extractAdvanceInfo(initialEditBooking)
    : { amount: "0", method: "Cash" };
  const [advanceAmount, setAdvanceAmount] = useState(initialAdvance.amount);
  const [advanceMethod, setAdvanceMethod] = useState(initialAdvance.method);
  const advanceDirtyRef = useRef(false);
  const [status, setStatus] = useState(initialEditBooking?.status || "Confirmed");
  const [lightSoundTeam, setLightSoundTeam] = useState(
    initialEditBooking?.light_sound_team_name || ""
  );
  const [djArtist, setDjArtist] = useState(
    initialEditBooking?.dj_artist_name || ""
  );
  const [workersNames, setWorkersNames] = useState(
    initialEditBooking?.workers_names || ""
  );
  const [notes, setNotes] = useState(initialEditBooking?.notes || "");

  useEffect(() => {
    if (!isEdit && presetDate && isValidISODate(presetDate)) {
      setEventDate(presetDate);
    }
  }, [isEdit, presetDate]);

  useEffect(() => {
    if (isEdit || !quotationIdParam || sourceQuotation) return;
    (async () => {
      setLoading(true);
      try {
        const q = await api.getQuotation(quotationIdParam);
        setSourceQuotation(q);
        setCustomerName(q.to_name || "");
        setPhone(q.phone || "");
        setLocation(q.venue || "");
        setServices(extractQuotationServices(q));
        if (q.total_amount != null) {
          setTotalAmount(String(q.total_amount));
        }
      } catch (err) {
        setLoadError(err.message || "Could not load quotation details.");
      } finally {
        setLoading(false);
      }
    })();
  }, [isEdit, quotationIdParam, sourceQuotation]);

  useEffect(() => {
    if (!id) return;
    (async () => {
      if (!initialEditBooking) setLoading(true);
      setLoadError("");
      try {
        const b = await api.getBooking(id);
        setCachedData(`booking:${id}`, b);
        setBookingNo(b.booking_no || "");
        setCustomerName(b.customer_name);
        setPhone(b.phone);
        setEventDate(b.event_date);
        setStartTime(formatTimeInput(b.start_time));
        setEndTime(formatTimeInput(b.end_time));
        setLocation(b.location);
        setServices(b.services);
        setTotalAmount(String(b.total_amount));
        if (!advanceDirtyRef.current) {
          const advInfo = extractAdvanceInfo(b);
          setAdvanceAmount(advInfo.amount);
          setAdvanceMethod(advInfo.method);
        }
        setStatus(b.status);
        setLightSoundTeam(b.light_sound_team_name || "");
        setDjArtist(b.dj_artist_name || "");
        setWorkersNames(b.workers_names || "");
        setNotes(b.notes || "");
      } catch (err) {
        setLoadError(err.message || "Failed to load booking.");
      } finally {
        setLoading(false);
      }
    })();
  }, [id]);

  const handleBookingAction = async () => {
    if (!isEdit || !id || !bookingAction) return;
    const action = bookingAction;
    setBookingAction(null);
    setActionBusy(true);
    setSubmitError("");
    try {
      if (action === "cancel") {
        const updated = await api.updateBooking(id, { status: "Cancelled" });
        patchBookingInCache(updated);
        navigate(`/bookings/${id}`, {
          replace: true,
          state: { booking: updated },
        });
      } else if (action === "delete") {
        await api.deleteBooking(id);
        removeBookingFromCache(id);
        navigate("/bookings", { replace: true });
      }
    } catch (err) {
      setSubmitError(err.message || "Action failed.");
    } finally {
      setActionBusy(false);
    }
  };

  const validate = () => {
    const next = {};
    if (!customerName.trim()) next.customer_name = "Customer name is required.";
    if (!isValidPhone(phone)) {
      next.phone = "Enter a valid phone number (7 to 15 digits).";
    }
    if (!isValidISODate(eventDate)) next.event_date = "Select a valid date.";
    if (!isValidHHMM(startTime)) next.start_time = "Enter valid start time.";
    if (!isValidHHMM(endTime)) next.end_time = "Enter valid end time.";
    if (isValidHHMM(startTime) && isValidHHMM(endTime) && endTime <= startTime) {
      next.end_time = "End time must be after start time.";
    }
    if (!location.trim()) next.location = "Location is required.";
    if (!services.trim()) next.services = "Services are required.";

    const total = Number(totalAmount);
    if (!totalAmount.trim() || Number.isNaN(total) || total <= 0) {
      next.total_amount = "Total amount must be greater than 0.";
    }

    const adv = Number(advanceAmount || "0");
    if (Number.isNaN(adv) || adv < 0) {
      next.advance_amount = "Advance cannot be negative.";
    } else if (!Number.isNaN(total) && adv > total) {
      next.advance_amount = "Advance cannot exceed total amount.";
    }

    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const commitSave = async () => {
    setSaving(true);
    setSubmitError("");
    try {
      const total = Number(totalAmount);
      if (isEdit) {
        const updatePayload = {
          customer_name: customerName.trim(),
          phone: phone.trim(),
          event_date: eventDate,
          start_time: `${startTime}:00`,
          end_time: `${endTime}:00`,
          location: location.trim(),
          services: services.trim(),
          total_amount: total,
          status,
          light_sound_team_name: lightSoundTeam.trim() || null,
          dj_artist_name: djArtist.trim() || null,
          workers_names: workersNames.trim() || null,
          notes: notes.trim() || null,
        };
        if (advanceDirtyRef.current) {
          updatePayload.advance_amount = Number(advanceAmount || "0");
          updatePayload.advance_method = advanceMethod;
        }
        const updated = await api.updateBooking(id, updatePayload);
        patchBookingInCache(updated);
        navigate(`/bookings/${id}`, { replace: true, state: { booking: updated } });
      } else {
        const adv = Number(advanceAmount || "0");
        const created = await api.createBooking({
          customer_name: customerName.trim(),
          phone: phone.trim(),
          event_date: eventDate,
          start_time: `${startTime}:00`,
          end_time: `${endTime}:00`,
          location: location.trim(),
          services: services.trim(),
          total_amount: total,
          status,
          light_sound_team_name: lightSoundTeam.trim() || null,
          dj_artist_name: djArtist.trim() || null,
          workers_names: workersNames.trim() || null,
          notes: notes.trim() || null,
          advance_amount: adv,
          advance_method: advanceMethod,
          advance_paid_on: getTodayISO(),
          advance_note: "Advance payment",
        });
        patchBookingInCache(created);
        if (sourceQuotation?.id && !sourceQuotation.booking_id) {
          void api
            .updateQuotation(sourceQuotation.id, {
              booking_id: created.id,
              to_name: sourceQuotation.to_name,
              phone: sourceQuotation.phone || null,
              venue: sourceQuotation.venue || null,
              from_name: sourceQuotation.from_name,
              sections: sourceQuotation.sections,
              total_label: sourceQuotation.total_label,
              total_amount: sourceQuotation.total_amount,
              note: sourceQuotation.note || null,
            })
            .catch(() => {});
        }
        let whatsappAutoSent = created.whatsapp_status === "sent";
        let whatsappAutoOpened = false;
        let whatsappNeedsTap = false;

        if (!whatsappAutoSent && created.status !== "Cancelled") {
          const outcome = openWhatsAppConfirmation(created, {
            allowRedirectFallback: false,
          });
          if (outcome === "opened") {
            whatsappAutoOpened = true;
          } else if (outcome === "blocked") {
            whatsappNeedsTap = true;
          }
        }

        navigate(`/bookings/${created.id}`, {
          replace: true,
          state: {
            booking: created,
            isNew: true,
            whatsappAutoSent,
            whatsappAutoOpened,
            whatsappNeedsTap,
          },
        });
      }
    } catch (err) {
      setSubmitError(err.message || "Could not save booking.");
    } finally {
      setSaving(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!validate()) return;
    if (isEdit && status === "Cancelled") {
      setCancelConfirmOpen(true);
      return;
    }

    setSaving(true);
    setSubmitError("");
    try {
      const cachedBookings = getCachedData("bookings:||");
      let conflicts = [];
      if (cachedBookings && getCachedAge("bookings:||") < 120000) {
        const startFull = `${startTime}:00`;
        const endFull = `${endTime}:00`;
        conflicts = cachedBookings.filter(
          (b) =>
            b.event_date === eventDate &&
            b.status !== "Cancelled" &&
            b.start_time < endFull &&
            b.end_time > startFull &&
            (!id || String(b.id) !== String(id))
        );
      } else {
        const conflictRes = await api.checkConflicts({
          date: eventDate,
          start: `${startTime}:00`,
          end: `${endTime}:00`,
          excludeId: id,
        });
        if (conflictRes.has_conflict) {
          conflicts = conflictRes.conflicts || [];
        }
      }

      if (conflicts.length > 0) {
        const lines = conflicts
          .map(
            (c) =>
              `• ${c.booking_no}: ${c.customer_name} (${formatTime(
                c.start_time
              )} – ${formatTime(c.end_time)}) at ${c.location}`
          )
          .join("\n");
        setSaving(false);
        setConflictWarningText(
          `Another booking already exists at this date and time:\n\n${lines}\n\nDo you still want to save this booking?`
        );
        return;
      }
    } catch {
      // If conflict check itself errors transiently, fall back to direct save attempt
    }

    await commitSave();
  };

  return (
    <div>
      <header className="top-header top-header-desktop-wide">
        <div className="top-header-left">
          <button
            type="button"
            className="back-btn"
            onClick={() => navigate(-1)}
          >
            ← Back
          </button>
          <h1 className="top-header-title">
            {isEdit ? "Edit Booking" : "New Booking"}
          </h1>
        </div>
      </header>

      <main className="page-body page-body-desktop-wide">
        {loading ? (
          <div className="center-state">Loading booking...</div>
        ) : loadError ? (
          <div className="alert-error">{loadError}</div>
        ) : (
          <>
            {!isEdit && sourceQuotation ? (
              <div className="alert-info" style={{ fontWeight: 600 }}>
                Converting <strong>{sourceQuotation.quotation_no}</strong> (
                {sourceQuotation.to_name}) — enter phone, event date, time &amp;
                venue to save the booking.
              </div>
            ) : null}
            <form className="card" onSubmit={handleSubmit}>
            {submitError ? <div className="alert-error">{submitError}</div> : null}

            <div className="desktop-two-col-form">
              <div className="desktop-form-col">
                <div className="field">
              <label className="field-label">
                Customer Name <span className="field-req">*</span>
              </label>
              <input
                className={`input ${errors.customer_name ? "input-error" : ""}`}
                value={customerName}
                onChange={(e) => setCustomerName(e.target.value)}
              />
              {errors.customer_name ? (
                <div className="error-msg">{errors.customer_name}</div>
              ) : null}
            </div>

            <div className="field">
              <label className="field-label">
                Phone <span className="field-req">*</span>
              </label>
              <input
                className={`input ${errors.phone ? "input-error" : ""}`}
                type="tel"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
              />
              {errors.phone ? <div className="error-msg">{errors.phone}</div> : null}
            </div>

            <div className="field">
              <label className="field-label">
                Event Date <span className="field-req">*</span>
              </label>
              <DateInput
                className={`input ${errors.event_date ? "input-error" : ""}`}
                value={eventDate}
                onChange={(e) => setEventDate(e.target.value)}
              />
              {errors.event_date ? (
                <div className="error-msg">{errors.event_date}</div>
              ) : null}
            </div>

            <div className="two-col">
              <div className="field">
                <label className="field-label">
                  Start Time <span className="field-req">*</span>
                </label>
                <input
                  className={`input ${errors.start_time ? "input-error" : ""}`}
                  type="time"
                  value={startTime}
                  onChange={(e) => setStartTime(e.target.value)}
                />
                {errors.start_time ? (
                  <div className="error-msg">{errors.start_time}</div>
                ) : null}
              </div>

              <div className="field">
                <label className="field-label">
                  End Time <span className="field-req">*</span>
                </label>
                <input
                  className={`input ${errors.end_time ? "input-error" : ""}`}
                  type="time"
                  value={endTime}
                  onChange={(e) => setEndTime(e.target.value)}
                />
                {errors.end_time ? (
                  <div className="error-msg">{errors.end_time}</div>
                ) : null}
              </div>
            </div>

            <div className="field">
              <label className="field-label">
                Location / Venue <span className="field-req">*</span>
              </label>
              <input
                className={`input ${errors.location ? "input-error" : ""}`}
                value={location}
                onChange={(e) => setLocation(e.target.value)}
              />
              {errors.location ? (
                <div className="error-msg">{errors.location}</div>
              ) : null}
            </div>

            <div className="field">
              <label className="field-label">
                Services <span className="field-req">*</span>
              </label>
              <textarea
                className={`textarea ${errors.services ? "input-error" : ""}`}
                value={services}
                onChange={(e) => setServices(e.target.value)}
              />
              {errors.services ? (
                <div className="error-msg">{errors.services}</div>
              ) : null}
            </div>
              </div>

              <div className="desktop-form-col">
                <div className="field">
              <label className="field-label">
                Total Amount (₹) <span className="field-req">*</span>
              </label>
              <input
                className={`input ${errors.total_amount ? "input-error" : ""}`}
                type="number"
                min="1"
                step="any"
                value={totalAmount}
                onChange={(e) => setTotalAmount(e.target.value)}
              />
              {errors.total_amount ? (
                <div className="error-msg">{errors.total_amount}</div>
              ) : null}
            </div>

            <div style={{ marginBottom: 14 }}>
              <div className="field">
                <label className="field-label">
                  Advance Amount (₹) (Optional)
                </label>
                <input
                  className={`input ${
                    errors.advance_amount ? "input-error" : ""
                  }`}
                  type="number"
                  min="0"
                  step="any"
                  value={advanceAmount}
                  onChange={(e) => {
                    advanceDirtyRef.current = true;
                    setAdvanceAmount(e.target.value);
                  }}
                />
                {errors.advance_amount ? (
                  <div className="error-msg">{errors.advance_amount}</div>
                ) : (
                  <div className="helper-msg">
                    {isEdit
                      ? "Updating this adjusts the booking advance payment and balance."
                      : "Saved automatically as the first payment if > 0."}
                  </div>
                )}
              </div>
              <label className="field-label">Advance Method</label>
              <div className="chips" style={{ marginBottom: 0 }}>
                {PAYMENT_METHODS.map((m) => (
                  <button
                    key={m}
                    type="button"
                    className={`chip ${advanceMethod === m ? "active" : ""}`}
                    onClick={() => {
                      advanceDirtyRef.current = true;
                      setAdvanceMethod(m);
                    }}
                  >
                    {m}
                  </button>
                ))}
              </div>
            </div>

            {isEdit ? (
              <div className="field">
                <label className="field-label">Status</label>
                <div className="chips" style={{ marginBottom: 0 }}>
                  {STATUSES.map((s) => (
                    <button
                      key={s}
                      type="button"
                      className={`chip ${status === s ? "active" : ""}`}
                      onClick={() => setStatus(s)}
                    >
                      {s}
                    </button>
                  ))}
                </div>
              </div>
            ) : null}

            <div className="field">
              <label className="field-label">Light &amp; Sound Team Name</label>
              <input
                className="input"
                value={lightSoundTeam}
                onChange={(e) => setLightSoundTeam(e.target.value)}
              />
            </div>

            <div className="field">
              <label className="field-label">DJ Artist Name</label>
              <input
                className="input"
                value={djArtist}
                onChange={(e) => setDjArtist(e.target.value)}
              />
            </div>

            <div className="field">
              <label className="field-label">Workers' Names</label>
              <textarea
                className="textarea"
                value={workersNames}
                onChange={(e) => setWorkersNames(e.target.value)}
              />
            </div>

            <div className="field">
              <label className="field-label">Notes</label>
              <textarea
                className="textarea"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
              />
            </div>
              </div>
            </div>

            <button
              className="btn btn-primary desktop-submit-btn"
              type="submit"
              disabled={saving || actionBusy}
            >
              {saving
                ? "Saving..."
                : isEdit
                  ? "Save Changes"
                  : "Save Booking"}
            </button>

            {isEdit ? (
              <div style={{ display: "grid", gap: 10, marginTop: 10 }}>
                {status !== "Cancelled" ? (
                  <button
                    type="button"
                    className="btn btn-warn-outline desktop-submit-btn"
                    style={{ marginTop: 0 }}
                    disabled={saving || actionBusy}
                    onClick={() => setBookingAction("cancel")}
                  >
                    {actionBusy ? "Please wait..." : "Cancel Booking"}
                  </button>
                ) : null}

                <button
                  type="button"
                  className="btn btn-danger-outline desktop-submit-btn"
                  style={{ marginTop: 0 }}
                  disabled={saving || actionBusy}
                  onClick={() => setBookingAction("delete")}
                >
                  {actionBusy ? "Please wait..." : "Delete Booking"}
                </button>
              </div>
            ) : null}
          </form>
          </>
        )}
      </main>

      <ConfirmModal
        open={cancelConfirmOpen}
        title="Cancel This Booking?"
        message="Are you sure you want to mark this booking as Cancelled?"
        confirmLabel="Yes, Mark Cancelled"
        onCancel={() => setCancelConfirmOpen(false)}
        onConfirm={() => {
          setCancelConfirmOpen(false);
          void commitSave();
        }}
      />

      <ConfirmModal
        open={Boolean(conflictWarningText)}
        title="Double-Booking Warning"
        message={conflictWarningText}
        confirmLabel="Save Anyway"
        cancelLabel="Change Time"
        confirmVariant="btn-warn-outline"
        onCancel={() => setConflictWarningText("")}
        onConfirm={() => {
          setConflictWarningText("");
          void commitSave();
        }}
      />

      <ConfirmModal
        open={bookingAction !== null}
        title={bookingAction === "delete" ? "Delete Booking?" : "Cancel Booking?"}
        message={
          bookingAction === "delete"
            ? `Permanently delete ${bookingNo || "this booking"}${customerName ? ` (${customerName})` : ""} and all its payments?`
            : `Mark ${bookingNo || "this booking"}${customerName ? ` (${customerName})` : ""} as Cancelled?`
        }
        confirmLabel={bookingAction === "delete" ? "Delete" : "Yes, Cancel"}
        confirmVariant={
          bookingAction === "delete" ? "btn-danger-outline" : "btn-warn-outline"
        }
        onCancel={() => setBookingAction(null)}
        onConfirm={() => void handleBookingAction()}
      />
    </div>
  );
}
