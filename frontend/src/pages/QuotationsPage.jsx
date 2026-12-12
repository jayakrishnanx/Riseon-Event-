import React, { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  api,
  getCachedData,
  invalidateQuotationsCache,
  setCachedData,
} from "../api/client";
import { ConfirmModal } from "../components/ConfirmModal";
import { formatDate, formatINR } from "../utils/format";
import { shareOrDownloadPdf, triggerBlobDownload } from "../utils/pdfShare";

const ONE_DAY_MS = 24 * 60 * 60 * 1000;

function filterActiveQuotations(list) {
  if (!Array.isArray(list)) return [];
  const now = Date.now();
  return list.filter((item) => {
    if (!item?.converted_at) return true;
    const convertedMs = new Date(item.converted_at).getTime();
    return Number.isNaN(convertedMs) || now - convertedMs < ONE_DAY_MS;
  });
}

export function QuotationsPage() {
  const navigate = useNavigate();

  const [search, setSearch] = useState("");
  const cacheKey = `quotations:${search}`;
  const [items, setItems] = useState(() =>
    filterActiveQuotations(getCachedData("quotations:") || [])
  );
  const [loading, setLoading] = useState(() => !getCachedData("quotations:"));
  const [busyId, setBusyId] = useState(null);
  const [error, setError] = useState("");
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [previewBlob, setPreviewBlob] = useState(null);
  const [previewName, setPreviewName] = useState("Quotation.pdf");

  const loadQuotations = useCallback(async () => {
    const cached = getCachedData(cacheKey);
    if (cached) {
      setItems(filterActiveQuotations(cached));
      setLoading(false);
    } else {
      setLoading(true);
    }
    setError("");
    try {
      const data = await api.listQuotations(search);
      setItems(data);
      setCachedData(cacheKey, data);
    } catch (err) {
      if (!cached) setError(err.message || "Failed to load quotations.");
    } finally {
      setLoading(false);
    }
  }, [cacheKey, search]);

  useEffect(() => {
    if (!search) {
      void loadQuotations();
      return undefined;
    }
    const t = setTimeout(() => void loadQuotations(), 150);
    return () => clearTimeout(t);
  }, [loadQuotations, search]);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const handlePreview = async (q) => {
    setBusyId(q.id);
    setError("");
    try {
      const blob = await api.downloadQuotationBlob(q.id);
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      setPreviewBlob(blob);
      setPreviewName(`${q.quotation_no}_${q.to_name.replace(/\s+/g, "_")}.pdf`);
      setPreviewUrl(URL.createObjectURL(blob));
    } catch (err) {
      setError(err.message || "Could not load PDF.");
    } finally {
      setBusyId(null);
    }
  };

  const handleShare = async (q) => {
    setBusyId(q.id);
    setError("");
    try {
      const blob = await api.downloadQuotationBlob(q.id);
      await shareOrDownloadPdf(
        blob,
        `${q.quotation_no}_${q.to_name.replace(/\s+/g, "_")}.pdf`,
        `${q.to_name} Event Quotation`
      );
    } catch (err) {
      setError(err.message || "Could not share PDF.");
    } finally {
      setBusyId(null);
    }
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    const target = deleteTarget;
    setDeleteTarget(null);
    setBusyId(target.id);
    try {
      await api.deleteQuotation(target.id);
      invalidateQuotationsCache();
      setItems((prev) => prev.filter((item) => item.id !== target.id));
    } catch (err) {
      setError(err.message || "Could not delete quotation.");
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div>
      <header className="top-header">
        <h1 className="top-header-title">Quotations</h1>
      </header>

      <main className="page-body">
        <div className="card filter-toolbar quotations-toolbar" style={{ padding: 12 }}>
          <div className="mini-row filter-search-box" style={{ marginBottom: 10 }}>
            <input
              className="input"
              type="search"
              placeholder="Search client, phone, venue or QT..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <button
            type="button"
            className="btn btn-primary quotations-new-btn"
            onClick={() => navigate("/quotations/new")}
          >
            + Create New Quotation
          </button>
        </div>

        {error ? <div className="alert-error">{error}</div> : null}

        {loading ? (
          <div className="center-state">Loading quotations...</div>
        ) : items.length === 0 ? (
          <div className="card center-state">
            <div style={{ fontWeight: 800, fontSize: 18, marginBottom: 6 }}>
              No Quotations Yet
            </div>
            <div>
              Tap <strong>+ Create New Quotation</strong> above to generate a
              client quotation PDF on your Riseon letterhead.
            </div>
          </div>
        ) : (
          <div className="cards-grid">
            {items.map((q) => (
              <div key={q.id} className="card" style={{ marginBottom: 0 }}>
                <div className="booking-top">
                  <span className="booking-no">
                    {q.quotation_no}
                    {q.booking_id ? (
                      <span
                        className="badge badge-Completed"
                        style={{ marginLeft: 8 }}
                      >
                        Booked
                      </span>
                    ) : null}
                  </span>
                  <span style={{ fontSize: 13, color: "var(--text-sec)" }}>
                    {formatDate(q.created_at.slice(0, 10))}
                  </span>
                </div>

                <h3 className="customer-name" style={{ marginBottom: 4 }}>
                  {q.to_name}
                </h3>
                {q.phone || q.venue ? (
                  <div
                    style={{
                      fontSize: 13,
                      color: "var(--text-sec)",
                      marginBottom: 6,
                    }}
                  >
                    {[q.phone, q.venue].filter(Boolean).join(" • ")}
                  </div>
                ) : null}
                <div
                  style={{
                    fontSize: 18,
                    fontWeight: 800,
                    color: "var(--red)",
                    marginBottom: 8,
                  }}
                >
                  {formatINR(q.total_amount)}
                </div>
                <div
                  style={{
                    fontSize: 13,
                    color: "var(--text-sec)",
                    marginBottom: 12,
                  }}
                >
                  {q.sections.length} section
                  {q.sections.length === 1 ? "" : "s"} •{" "}
                  {q.sections.reduce((s, sec) => s + sec.items.length, 0)} items
                </div>

                <div className="btn-row" style={{ marginBottom: 8 }}>
                  <button
                    type="button"
                    className="btn btn-outline btn-sm"
                    disabled={busyId === q.id}
                    onClick={() => void handlePreview(q)}
                  >
                    Preview PDF
                  </button>
                  <button
                    type="button"
                    className="btn btn-green btn-sm"
                    disabled={busyId === q.id}
                    onClick={() => void handleShare(q)}
                  >
                    Share (WhatsApp)
                  </button>
                </div>

                <div className="btn-row" style={{ marginBottom: 8 }}>
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    disabled={busyId === q.id}
                    onClick={() => navigate(`/quotations/${q.id}/edit`)}
                  >
                    Edit
                  </button>
                  <button
                    type="button"
                    className="btn btn-danger-outline btn-sm"
                    disabled={busyId === q.id}
                    onClick={() => setDeleteTarget(q)}
                  >
                    Delete
                  </button>
                </div>

                {q.booking_id ? (
                  <div className="btn-row">
                    <button
                      type="button"
                      className="btn btn-outline btn-sm"
                      disabled={busyId === q.id}
                      onClick={() => navigate(`/bookings/${q.booking_id}`)}
                    >
                      View Booking
                    </button>
                    <button
                      type="button"
                      className="btn btn-magic-agreement btn-sm"
                      disabled={busyId === q.id}
                      onClick={() =>
                        navigate(`/bookings/new?quotationId=${q.id}`, {
                          state: { quotation: q },
                        })
                      }
                    >
                      Convert Again
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    className="btn btn-magic-agreement btn-sm"
                    disabled={busyId === q.id}
                    onClick={() =>
                      navigate(`/bookings/new?quotationId=${q.id}`, {
                        state: { quotation: q },
                      })
                    }
                  >
                    📅 Convert to Booking
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </main>

      <ConfirmModal
        open={Boolean(deleteTarget)}
        title="Delete Quotation?"
        message={`Delete ${deleteTarget?.quotation_no} for ${deleteTarget?.to_name}?`}
        confirmLabel="Delete"
        onCancel={() => setDeleteTarget(null)}
        onConfirm={() => void handleDelete()}
      />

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
                  if (previewBlob) triggerBlobDownload(previewBlob, previewName);
                }}
              >
                Download PDF
              </button>
              <button
                type="button"
                className="btn btn-green btn-sm"
                onClick={() => {
                  if (previewBlob) {
                    void shareOrDownloadPdf(previewBlob, previewName, previewName);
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
