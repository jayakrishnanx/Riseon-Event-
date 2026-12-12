import React, { useEffect, useState } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { formatINR, isValidPhone } from "../utils/format";
import { shareOrDownloadPdf, triggerBlobDownload } from "../utils/pdfShare";

function moveItem(arr, from, to) {
  if (to < 0 || to >= arr.length) return arr;
  const copy = [...arr];
  const [moved] = copy.splice(from, 1);
  copy.splice(to, 0, moved);
  return copy;
}

export function QuotationBuilderPage() {
  const { id } = useParams();
  const [searchParams] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const isEdit = Boolean(id);
  const linkedBookingId = searchParams.get("bookingId");
  const cameFromBooking = Boolean(location.state?.fromBooking || linkedBookingId);
  const stateBooking = location.state?.booking;

  const [bookingId, setBookingId] = useState(
    linkedBookingId ? Number(linkedBookingId) : null
  );
  const [toName, setToName] = useState(() =>
    !isEdit && stateBooking ? stateBooking.customer_name || "" : ""
  );
  const [phone, setPhone] = useState(() =>
    !isEdit && stateBooking ? stateBooking.phone || "" : ""
  );
  const [venue, setVenue] = useState(() =>
    !isEdit && stateBooking ? stateBooking.location || "" : ""
  );
  const [sections, setSections] = useState(() => {
    if (!isEdit && stateBooking?.services) {
      const parsed = stateBooking.services
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      if (parsed.length > 0) {
        return [{ title: "EVENT SERVICES & EQUIPMENT", items: parsed }];
      }
    }
    return [];
  });
  const [totalLabel, setTotalLabel] = useState("TOTAL COMBO AMOUNT (MRP):");
  const [totalAmount, setTotalAmount] = useState(() =>
    !isEdit && stateBooking?.total_amount != null
      ? String(stateBooking.total_amount)
      : ""
  );
  const [note, setNote] = useState(
    "We guarantee complete and uniform sound coverage throughout the entire event area."
  );

  const [loading, setLoading] = useState(
    isEdit || (Boolean(linkedBookingId) && !stateBooking)
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [statusMsg, setStatusMsg] = useState("");
  const [savedQuotation, setSavedQuotation] = useState(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [previewBlob, setPreviewBlob] = useState(null);

  useEffect(() => {
    (async () => {
      if (isEdit) {
        setLoading(true);
        try {
          const q = await api.getQuotation(id);
          setBookingId(q.booking_id);
          setToName(q.to_name);
          setPhone(q.phone || "");
          setVenue(q.venue || "");
          setSections(q.sections);
          setTotalLabel(q.total_label);
          setTotalAmount(String(q.total_amount));
          setNote(q.note || "");
          setSavedQuotation(q);
        } catch (err) {
          setError(err.message || "Failed to load quotation.");
        } finally {
          setLoading(false);
        }
      } else if (linkedBookingId) {
        if (stateBooking) {
          setLoading(false);
          return;
        }
        setLoading(true);
        try {
          const b = await api.getBooking(linkedBookingId);
          setBookingId(b.id);
          setToName(b.customer_name);
          setPhone(b.phone || "");
          setVenue(b.location || "");
          setTotalAmount(String(b.total_amount));
          const parsedServices = b.services
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean);
          if (parsedServices.length > 0) {
            setSections([
              {
                title: "EVENT SERVICES & EQUIPMENT",
                items: parsedServices,
              },
            ]);
          }
        } catch (err) {
          setError(err.message || "Failed to load booking details.");
        } finally {
          setLoading(false);
        }
      }
    })();
  }, [id, isEdit, linkedBookingId, stateBooking]);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const buildPayload = () => {
    setError("");
    if (!toName.trim()) {
      setError("Please enter the TO client / school / company name.");
      return null;
    }
    if (phone.trim() && !isValidPhone(phone.trim())) {
      setError("Please enter a valid phone number.");
      return null;
    }

    const cleanedSections = sections
      .map((s) => ({
        title: s.title.trim(),
        items: s.items.map((it) => it.trim()).filter(Boolean),
      }))
      .filter((s) => s.title && s.items.length > 0);

    if (cleanedSections.length === 0) {
      setError("Add at least one section with a title and one item.");
      return null;
    }

    const amt = Number(totalAmount);
    if (!totalAmount.trim() || Number.isNaN(amt) || amt <= 0) {
      setError("Total amount must be greater than 0.");
      return null;
    }

    return {
      booking_id: bookingId,
      to_name: toName.trim(),
      phone: phone.trim() || null,
      venue: venue.trim() || null,
      from_name: savedQuotation?.from_name || "Riseon Event Planners",
      sections: cleanedSections,
      total_label: totalLabel.trim() || "TOTAL COMBO AMOUNT (MRP):",
      total_amount: amt,
      note: note.trim() || null,
    };
  };

  const openPreviewBlob = (blob) => {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setPreviewBlob(blob);
    setPreviewUrl(URL.createObjectURL(blob));
  };

  const handlePreview = async () => {
    const payload = buildPayload();
    if (!payload) return;
    setBusy(true);
    setStatusMsg("");
    try {
      const blob = await api.previewQuotationBlob(payload);
      openPreviewBlob(blob);
    } catch (err) {
      setError(err.message || "Could not preview quotation PDF.");
    } finally {
      setBusy(false);
    }
  };

  const handleSave = async () => {
    const payload = buildPayload();
    if (!payload) return;
    setBusy(true);
    setStatusMsg("");
    try {
      const saved = isEdit
        ? await api.updateQuotation(id, payload)
        : await api.createQuotation(payload);
      setSavedQuotation(saved);
      setStatusMsg(
        `Saved ${saved.quotation_no} for ${saved.to_name} (${formatINR(
          saved.total_amount
        )}).`
      );
      const blob = await api.downloadQuotationBlob(saved.id);
      openPreviewBlob(blob);
    } catch (err) {
      setError(err.message || "Could not save quotation.");
    } finally {
      setBusy(false);
    }
  };

  const pdfFilename = `${
    savedQuotation?.quotation_no || "Riseon_Quotation"
  }_${(toName || "Client").trim().replace(/\s+/g, "_")}.pdf`;

  const handleBack = () => {
    if (location.state?.fromBooking) {
      navigate(-1);
      return;
    }
    if (linkedBookingId) {
      navigate(`/bookings/${linkedBookingId}`, { replace: true });
      return;
    }
    navigate("/quotations");
  };

  return (
    <div>
      <header className="top-header top-header-narrow">
        <div className="top-header-left">
          <button
            type="button"
            className="back-btn"
            onClick={handleBack}
          >
            {cameFromBooking ? "← Back" : "← Quotations"}
          </button>
          <h1 className="top-header-title">
            {isEdit
              ? `Edit ${savedQuotation?.quotation_no || "Quotation"}`
              : "New Quotation"}
          </h1>
        </div>
      </header>

      <main className="page-body page-body-narrow">
        {loading ? (
          <div className="center-state">Loading quotation...</div>
        ) : (
          <>
            {error ? <div className="alert-error">{error}</div> : null}
            {statusMsg ? (
              <div
                className="card"
                style={{
                  background: "var(--green-soft)",
                  color: "var(--green)",
                  fontWeight: 700,
                }}
              >
                {statusMsg}
              </div>
            ) : null}

            <div className="card">
              <div className="field">
                <label className="field-label">
                  TO (Client / School / Company){" "}
                  <span className="field-req">*</span>
                </label>
                <input
                  className="input"
                  value={toName}
                  onChange={(e) => setToName(e.target.value)}
                />
              </div>

              <div className="field">
                <label className="field-label">Phone Number</label>
                <input
                  className="input"
                  type="tel"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                />
              </div>

              <div className="field" style={{ marginBottom: 0 }}>
                <label className="field-label">Venue</label>
                <input
                  className="input"
                  value={venue}
                  onChange={(e) => setVenue(e.target.value)}
                />
              </div>
            </div>

            <div className="card">
              <h2 style={{ margin: "0 0 12px", fontSize: 18, fontWeight: 800 }}>
                Sections &amp; Items
              </h2>

              {sections.length === 0 ? (
                <div className="helper-msg" style={{ marginBottom: 12 }}>
                  No sections added yet. Tap <strong>+ Add Section</strong> below to add a section and its items.
                </div>
              ) : null}

              {sections.map((sec, sIdx) => (
                <div key={`sec-${sIdx}`} className="group-box">
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      marginBottom: 8,
                    }}
                  >
                    <span className="booking-no">Section {sIdx + 1}</span>
                    <div style={{ display: "flex", gap: 6 }}>
                      <button
                        type="button"
                        className="mini-btn"
                        disabled={sIdx === 0}
                        onClick={() =>
                          setSections((prev) => moveItem(prev, sIdx, sIdx - 1))
                        }
                      >
                        ▲
                      </button>
                      <button
                        type="button"
                        className="mini-btn"
                        disabled={sIdx === sections.length - 1}
                        onClick={() =>
                          setSections((prev) => moveItem(prev, sIdx, sIdx + 1))
                        }
                      >
                        ▼
                      </button>
                      <button
                        type="button"
                        className="mini-btn mini-btn-del"
                        onClick={() =>
                          setSections((prev) =>
                            prev.filter((_, idx) => idx !== sIdx)
                          )
                        }
                      >
                        ✕
                      </button>
                    </div>
                  </div>

                  <div className="field" style={{ marginBottom: 10 }}>
                    <input
                      className="input"
                      value={sec.title}
                      onChange={(e) =>
                        setSections((prev) =>
                          prev.map((s, idx) =>
                            idx === sIdx ? { ...s, title: e.target.value } : s
                          )
                        )
                      }
                      placeholder="Section heading"
                    />
                  </div>

                  {sec.items.map((item, iIdx) => (
                    <div key={`item-${sIdx}-${iIdx}`} className="mini-row">
                      <span
                        style={{
                          minWidth: 20,
                          fontSize: 13,
                          fontWeight: 800,
                          color: "var(--text-sec)",
                        }}
                      >
                        {iIdx + 1}.
                      </span>
                      <input
                        className="input"
                        value={item}
                        onChange={(e) =>
                          setSections((prev) =>
                            prev.map((s, idx) =>
                              idx === sIdx
                                ? {
                                    ...s,
                                    items: s.items.map((x, j) =>
                                      j === iIdx ? e.target.value : x
                                    ),
                                  }
                                : s
                            )
                          )
                        }
                        placeholder="Item"
                      />
                      <button
                        type="button"
                        className="mini-btn"
                        disabled={iIdx === 0}
                        onClick={() =>
                          setSections((prev) =>
                            prev.map((s, idx) =>
                              idx === sIdx
                                ? {
                                    ...s,
                                    items: moveItem(s.items, iIdx, iIdx - 1),
                                  }
                                : s
                            )
                          )
                        }
                      >
                        ▲
                      </button>
                      <button
                        type="button"
                        className="mini-btn"
                        disabled={iIdx === sec.items.length - 1}
                        onClick={() =>
                          setSections((prev) =>
                            prev.map((s, idx) =>
                              idx === sIdx
                                ? {
                                    ...s,
                                    items: moveItem(s.items, iIdx, iIdx + 1),
                                  }
                                : s
                            )
                          )
                        }
                      >
                        ▼
                      </button>
                      <button
                        type="button"
                        className="mini-btn mini-btn-del"
                        onClick={() =>
                          setSections((prev) =>
                            prev.map((s, idx) =>
                              idx === sIdx
                                ? {
                                    ...s,
                                    items: s.items.filter(
                                      (_, j) => j !== iIdx
                                    ),
                                  }
                                : s
                            )
                          )
                        }
                      >
                        ✕
                      </button>
                    </div>
                  ))}

                  <button
                    type="button"
                    className="btn btn-outline btn-sm"
                    onClick={() =>
                      setSections((prev) =>
                        prev.map((s, idx) =>
                          idx === sIdx ? { ...s, items: [...s.items, ""] } : s
                        )
                      )
                    }
                  >
                    + Add Item
                  </button>
                </div>
              ))}

              <button
                type="button"
                className="btn btn-outline"
                onClick={() =>
                  setSections((prev) => [...prev, { title: "", items: [] }])
                }
              >
                + Add Section
              </button>
            </div>

            <div className="card">
              <div className="field">
                <label className="field-label">Total Label</label>
                <input
                  className="input"
                  value={totalLabel}
                  onChange={(e) => setTotalLabel(e.target.value)}
                />
              </div>

              <div className="field">
                <label className="field-label">
                  Total Amount (₹) <span className="field-req">*</span>
                </label>
                <input
                  className="input"
                  type="number"
                  min="1"
                  step="any"
                  value={totalAmount}
                  onChange={(e) => setTotalAmount(e.target.value)}
                />
              </div>

              <div className="field" style={{ marginBottom: 0 }}>
                <label className="field-label">Note (Optional)</label>
                <textarea
                  className="textarea"
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                />
              </div>
            </div>

            <div className="btn-row">
              <button
                type="button"
                className="btn btn-outline"
                disabled={busy}
                onClick={() => void handlePreview()}
              >
                {busy ? "Working..." : "Preview PDF"}
              </button>
              <button
                type="button"
                className="btn btn-primary"
                disabled={busy}
                onClick={() => void handleSave()}
              >
                {busy
                  ? "Saving..."
                  : isEdit
                    ? "Update Quotation"
                    : "Save Quotation PDF"}
              </button>
            </div>

            {savedQuotation && !savedQuotation.booking_id ? (
              <button
                type="button"
                className="btn btn-magic-agreement"
                style={{ marginTop: 10 }}
                disabled={busy}
                onClick={() =>
                  navigate(`/bookings/new?quotationId=${savedQuotation.id}`, {
                    state: { quotation: savedQuotation },
                  })
                }
              >
                📅 Convert Quotation to Booking
              </button>
            ) : null}
          </>
        )}
      </main>

      {previewUrl ? (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div
            className="modal-card"
            style={{
              maxWidth: 520,
              height: "88dvh",
              display: "flex",
              flexDirection: "column",
              padding: 12,
            }}
          >
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                marginBottom: 10,
              }}
            >
              <h2 style={{ margin: 0, fontSize: 18, fontWeight: 800 }}>
                Quotation PDF Preview
              </h2>
              <button
                type="button"
                className="btn btn-outline btn-sm"
                style={{ width: "auto" }}
                onClick={() => {
                  URL.revokeObjectURL(previewUrl);
                  setPreviewUrl("");
                  setPreviewBlob(null);
                }}
              >
                Close
              </button>
            </div>

            <iframe
              src={previewUrl}
              title="Quotation PDF Preview"
              style={{
                flex: 1,
                width: "100%",
                border: "1px solid var(--border)",
                borderRadius: 10,
                marginBottom: 10,
              }}
            />

            <div className="btn-row">
              <button
                type="button"
                className="btn btn-outline btn-sm"
                onClick={() => {
                  if (previewBlob) triggerBlobDownload(previewBlob, pdfFilename);
                }}
              >
                Download PDF
              </button>
              <button
                type="button"
                className="btn btn-green btn-sm"
                onClick={() => {
                  if (previewBlob) {
                    void shareOrDownloadPdf(
                      previewBlob,
                      pdfFilename,
                      `${toName} Quotation`
                    );
                  }
                }}
              >
                Share (WhatsApp)
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
