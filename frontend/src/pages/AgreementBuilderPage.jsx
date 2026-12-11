import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api/client";
import { formatDate, formatINR } from "../utils/format";
import { shareOrDownloadPdf, triggerBlobDownload } from "../utils/pdfShare";

function moveItem(arr, from, to) {
  if (to < 0 || to >= arr.length) return arr;
  const copy = [...arr];
  const [item] = copy.splice(from, 1);
  copy.splice(to, 0, item);
  return copy;
}

export function AgreementBuilderPage() {
  const { id } = useParams();
  const navigate = useNavigate();

  const [booking, setBooking] = useState(null);
  const [groups, setGroups] = useState([]);
  const [duration, setDuration] = useState("2 hours");
  const [paymentRows, setPaymentRows] = useState([]);
  const [clientItems, setClientItems] = useState([]);
  const [travelNote, setTravelNote] = useState("");
  const [versions, setVersions] = useState([]);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [statusMsg, setStatusMsg] = useState("");
  const [previewUrl, setPreviewUrl] = useState("");
  const [previewBlob, setPreviewBlob] = useState(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [b, defaults, existing] = await Promise.all([
        api.getBooking(id),
        api.getAgreementDefaults(id),
        api.listAgreements(id),
      ]);
      setBooking(b);
      setGroups(
        defaults.services_groups?.length
          ? defaults.services_groups
          : [{ title: "FOAM PARTY", items: [""] }]
      );
      setDuration(defaults.duration || "2 hours");
      setPaymentRows(
        defaults.payment_rows?.length
          ? defaults.payment_rows.map((r) => ({
              description: r.description,
              amount: String(r.amount),
            }))
          : [{ description: b.services, amount: String(b.total_amount) }]
      );
      setClientItems(defaults.client_provided_items || []);
      setTravelNote(defaults.travel_note || "");
      setVersions(existing || []);
    } catch (err) {
      setError(err.message || "Failed to load agreement data.");
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const computedTotal = useMemo(() => {
    return paymentRows.reduce((sum, r) => {
      const n = Number(r.amount);
      return sum + (!Number.isNaN(n) && n > 0 ? n : 0);
    }, 0);
  }, [paymentRows]);

  const buildPayload = () => {
    setError("");
    const cleanedGroups = groups
      .map((g) => ({
        title: g.title.trim(),
        items: g.items.map((it) => it.trim()).filter(Boolean),
      }))
      .filter((g) => g.title && g.items.length > 0);

    if (cleanedGroups.length === 0) {
      setError("Add at least one service group with a title and at least one item.");
      return null;
    }
    if (!duration.trim()) {
      setError("Please enter the event duration.");
      return null;
    }

    const cleanedPayments = [];
    for (const row of paymentRows) {
      const desc = row.description.trim();
      const amt = Number(row.amount);
      if (!desc || Number.isNaN(amt) || amt <= 0) {
        setError("Every payment row needs a description and a positive amount.");
        return null;
      }
      cleanedPayments.push({ description: desc, amount: amt });
    }
    if (cleanedPayments.length === 0) {
      setError("Add at least one payment row.");
      return null;
    }

    return {
      services_groups: cleanedGroups,
      duration: duration.trim(),
      payment_rows: cleanedPayments,
      client_provided_items: clientItems.map((c) => c.trim()).filter(Boolean),
      travel_note: travelNote.trim(),
    };
  };

  const openPreviewBlob = (blob) => {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    const url = URL.createObjectURL(blob);
    setPreviewBlob(blob);
    setPreviewUrl(url);
  };

  const handlePreview = async () => {
    const payload = buildPayload();
    if (!payload) return;
    setBusy(true);
    setStatusMsg("");
    try {
      const blob = await api.previewAgreementBlob(id, payload);
      openPreviewBlob(blob);
    } catch (err) {
      setError(err.message || "Could not preview PDF.");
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
      const saved = await api.saveAgreement(id, payload);
      setVersions((prev) => [saved, ...prev]);
      setStatusMsg(
        `Saved Agreement Version ${saved.version} (${formatINR(
          saved.form_data.total_amount
        )} — ${saved.form_data.amount_in_words}).`
      );
      const blob = await api.downloadAgreementBlob(saved.id);
      openPreviewBlob(blob);
    } catch (err) {
      setError(err.message || "Could not save agreement.");
    } finally {
      setBusy(false);
    }
  };

  const handleOpenSaved = async (agreement) => {
    setBusy(true);
    setError("");
    try {
      const blob = await api.downloadAgreementBlob(agreement.id);
      openPreviewBlob(blob);
    } catch (err) {
      setError(err.message || "Could not open saved PDF.");
    } finally {
      setBusy(false);
    }
  };

  const handleShareSaved = async (agreement) => {
    setBusy(true);
    setError("");
    try {
      const blob = await api.downloadAgreementBlob(agreement.id);
      const filename = `${booking?.booking_no || "Riseon"}_Agreement_v${
        agreement.version
      }.pdf`;
      const result = await shareOrDownloadPdf(
        blob,
        filename,
        `${booking?.customer_name || ""} Agreement v${agreement.version}`
      );
      if (result === "downloaded") {
        setStatusMsg("PDF downloaded. You can now send it on WhatsApp.");
      }
    } catch (err) {
      setError(err.message || "Could not share PDF.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <header className="top-header">
        <div className="top-header-left">
          <button
            type="button"
            className="back-btn"
            onClick={() => navigate(`/bookings/${id}`)}
          >
            ← Back
          </button>
          <h1 className="top-header-title">
            Agreement {booking ? `• ${booking.booking_no}` : ""}
          </h1>
        </div>
      </header>

      <main className="page-body">
        {loading ? (
          <div className="center-state">Loading agreement builder...</div>
        ) : booking ? (
          <>
            <div className="alert-info">
              <div style={{ fontWeight: 800, marginBottom: 4 }}>
                Auto-Filled From Booking
              </div>
              <div>
                <strong>{booking.booking_no}</strong> • {booking.customer_name} (
                {booking.phone})
              </div>
              <div>
                {formatDate(booking.event_date)} • {booking.location}
              </div>
              <div style={{ fontSize: 13, marginTop: 4 }}>
                Original letterhead, Section 3 (10 PM police clause), Sections
                6–11 &amp; signature boxes stay fixed automatically.
              </div>
            </div>

            {error ? <div className="alert-error">{error}</div> : null}
            {statusMsg ? (
              <div
                className="card"
                style={{
                  background: "var(--green-bg)",
                  color: "var(--green)",
                  borderColor: "var(--green)",
                  fontWeight: 700,
                }}
              >
                {statusMsg}
              </div>
            ) : null}

            <div className="card">
              <h2 style={{ margin: "0 0 12px", fontSize: 18, fontWeight: 800 }}>
                1. Services &amp; Equipment
              </h2>

              {groups.map((group, gIdx) => (
                <div key={`g-${gIdx}`} className="group-box">
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      marginBottom: 8,
                    }}
                  >
                    <span className="booking-no">Group {gIdx + 1}</span>
                    <div style={{ display: "flex", gap: 6 }}>
                      <button
                        type="button"
                        className="mini-btn"
                        disabled={gIdx === 0}
                        onClick={() =>
                          setGroups((prev) => moveItem(prev, gIdx, gIdx - 1))
                        }
                      >
                        ▲
                      </button>
                      <button
                        type="button"
                        className="mini-btn"
                        disabled={gIdx === groups.length - 1}
                        onClick={() =>
                          setGroups((prev) => moveItem(prev, gIdx, gIdx + 1))
                        }
                      >
                        ▼
                      </button>
                      {groups.length > 1 ? (
                        <button
                          type="button"
                          className="mini-btn mini-btn-del"
                          onClick={() =>
                            setGroups((prev) =>
                              prev.filter((_, idx) => idx !== gIdx)
                            )
                          }
                        >
                          ✕
                        </button>
                      ) : null}
                    </div>
                  </div>

                  <div className="field" style={{ marginBottom: 10 }}>
                    <input
                      className="input"
                      value={group.title}
                      onChange={(e) =>
                        setGroups((prev) =>
                          prev.map((g, idx) =>
                            idx === gIdx ? { ...g, title: e.target.value } : g
                          )
                        )
                      }
                      placeholder="e.g. FOAM PARTY"
                    />
                  </div>

                  {group.items.map((item, iIdx) => (
                    <div key={`it-${gIdx}-${iIdx}`} className="mini-row">
                      <input
                        className="input"
                        value={item}
                        onChange={(e) =>
                          setGroups((prev) =>
                            prev.map((g, idx) =>
                              idx === gIdx
                                ? {
                                    ...g,
                                    items: g.items.map((x, j) =>
                                      j === iIdx ? e.target.value : x
                                    ),
                                  }
                                : g
                            )
                          )
                        }
                        placeholder="Equipment / service item"
                      />
                      <button
                        type="button"
                        className="mini-btn"
                        disabled={iIdx === 0}
                        onClick={() =>
                          setGroups((prev) =>
                            prev.map((g, idx) =>
                              idx === gIdx
                                ? {
                                    ...g,
                                    items: moveItem(g.items, iIdx, iIdx - 1),
                                  }
                                : g
                            )
                          )
                        }
                      >
                        ▲
                      </button>
                      <button
                        type="button"
                        className="mini-btn"
                        disabled={iIdx === group.items.length - 1}
                        onClick={() =>
                          setGroups((prev) =>
                            prev.map((g, idx) =>
                              idx === gIdx
                                ? {
                                    ...g,
                                    items: moveItem(g.items, iIdx, iIdx + 1),
                                  }
                                : g
                            )
                          )
                        }
                      >
                        ▼
                      </button>
                      {group.items.length > 1 ? (
                        <button
                          type="button"
                          className="mini-btn mini-btn-del"
                          onClick={() =>
                            setGroups((prev) =>
                              prev.map((g, idx) =>
                                idx === gIdx
                                  ? {
                                      ...g,
                                      items: g.items.filter((_, j) => j !== iIdx),
                                    }
                                  : g
                              )
                            )
                          }
                        >
                          ✕
                        </button>
                      ) : null}
                    </div>
                  ))}

                  <button
                    type="button"
                    className="btn btn-outline btn-sm"
                    onClick={() =>
                      setGroups((prev) =>
                        prev.map((g, idx) =>
                          idx === gIdx ? { ...g, items: [...g.items, ""] } : g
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
                  setGroups((prev) => [...prev, { title: "", items: [""] }])
                }
              >
                + Add Service Group
              </button>
            </div>

            <div className="card">
              <h2 style={{ margin: "0 0 10px", fontSize: 18, fontWeight: 800 }}>
                2. Event Duration
              </h2>
              <input
                className="input"
                value={duration}
                onChange={(e) => setDuration(e.target.value)}
                placeholder="e.g. 2 hours"
              />
            </div>

            <div className="card">
              <h2 style={{ margin: "0 0 12px", fontSize: 18, fontWeight: 800 }}>
                3. Payment Table
              </h2>
              {paymentRows.map((row, idx) => (
                <div key={`p-${idx}`} className="group-box">
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      marginBottom: 8,
                    }}
                  >
                    <span className="booking-no">Row {idx + 1}</span>
                    {paymentRows.length > 1 ? (
                      <button
                        type="button"
                        className="mini-btn mini-btn-del"
                        onClick={() =>
                          setPaymentRows((prev) =>
                            prev.filter((_, i) => i !== idx)
                          )
                        }
                      >
                        ✕
                      </button>
                    ) : null}
                  </div>
                  <div className="field" style={{ marginBottom: 8 }}>
                    <input
                      className="input"
                      value={row.description}
                      onChange={(e) =>
                        setPaymentRows((prev) =>
                          prev.map((r, i) =>
                            i === idx
                              ? { ...r, description: e.target.value }
                              : r
                          )
                        )
                      }
                      placeholder="e.g. Foam Machine & Sound System"
                    />
                  </div>
                  <input
                    className="input"
                    type="number"
                    min="1"
                    step="any"
                    value={row.amount}
                    onChange={(e) =>
                      setPaymentRows((prev) =>
                        prev.map((r, i) =>
                          i === idx ? { ...r, amount: e.target.value } : r
                        )
                      )
                    }
                    placeholder="Amount (₹)"
                  />
                </div>
              ))}

              <button
                type="button"
                className="btn btn-outline"
                style={{ marginBottom: 12 }}
                onClick={() =>
                  setPaymentRows((prev) => [
                    ...prev,
                    { description: "", amount: "" },
                  ])
                }
              >
                + Add Payment Row
              </button>

              <div className="alert-info" style={{ textAlign: "center", marginBottom: 12 }}>
                <div style={{ fontSize: 12, fontWeight: 800 }}>
                  CALCULATED TOTAL (USED IN ALL 3 PLACES)
                </div>
                <div style={{ fontSize: 24, fontWeight: 900, color: "var(--text)" }}>
                  {formatINR(computedTotal)}
                </div>
                {booking.paid_amount > 0 ? (
                  <div style={{ marginTop: 6, fontSize: 14, fontWeight: 700 }}>
                    Advance / Paid: {formatINR(booking.paid_amount)} • Remaining
                    Balance on PDF:{" "}
                    {formatINR(Math.max(computedTotal - booking.paid_amount, 0))}
                  </div>
                ) : null}
              </div>

              <div className="field" style={{ marginBottom: 0 }}>
                <label className="field-label">Travel / Diesel Note (Optional)</label>
                <textarea
                  className="textarea"
                  value={travelNote}
                  onChange={(e) => setTravelNote(e.target.value)}
                  placeholder="Optional note shown below the payment box"
                />
              </div>
            </div>

            <div className="card">
              <h2 style={{ margin: "0 0 12px", fontSize: 18, fontWeight: 800 }}>
                4. Things to Be Provided by Client
              </h2>
              {clientItems.map((item, idx) => (
                <div key={`c-${idx}`} className="mini-row">
                  <input
                    className="input"
                    value={item}
                    onChange={(e) =>
                      setClientItems((prev) =>
                        prev.map((c, i) => (i === idx ? e.target.value : c))
                      )
                    }
                    placeholder="e.g. Water supply / Diesel for generator"
                  />
                  <button
                    type="button"
                    className="mini-btn mini-btn-del"
                    onClick={() =>
                      setClientItems((prev) => prev.filter((_, i) => i !== idx))
                    }
                  >
                    ✕
                  </button>
                </div>
              ))}
              <button
                type="button"
                className="btn btn-outline"
                onClick={() => setClientItems((prev) => [...prev, ""])}
              >
                + Add Client Item
              </button>
            </div>

            <div className="btn-row" style={{ marginBottom: 14 }}>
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
                className="btn btn-navy"
                disabled={busy}
                onClick={() => void handleSave()}
              >
                {busy ? "Saving..." : "Save New Version"}
              </button>
            </div>

            {versions.length > 0 ? (
              <div className="card">
                <h2 style={{ margin: "0 0 8px", fontSize: 18, fontWeight: 800 }}>
                  Saved Versions ({versions.length})
                </h2>
                {versions.map((ver) => (
                  <div key={ver.id} className="detail-row">
                    <div style={{ fontWeight: 800, fontSize: 17 }}>
                      Version {ver.version} •{" "}
                      {formatINR(ver.form_data?.total_amount || 0)}
                    </div>
                    <div
                      style={{
                        fontSize: 14,
                        color: "var(--text-sec)",
                        marginBottom: 8,
                      }}
                    >
                      {formatDate(ver.created_at.slice(0, 10))}
                    </div>
                    <div className="btn-row">
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        disabled={busy}
                        onClick={() => void handleOpenSaved(ver)}
                      >
                        Preview
                      </button>
                      <button
                        type="button"
                        className="btn btn-green btn-sm"
                        disabled={busy}
                        onClick={() => void handleShareSaved(ver)}
                      >
                        Share / WhatsApp
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            ) : null}
          </>
        ) : null}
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
                Agreement PDF Preview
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
              title="Agreement PDF Preview"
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
                  if (previewBlob) {
                    triggerBlobDownload(
                      previewBlob,
                      `${booking?.booking_no || "Agreement"}.pdf`
                    );
                  }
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
                      `${booking?.booking_no || "Agreement"}.pdf`,
                      `${booking?.customer_name || ""} Agreement`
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
