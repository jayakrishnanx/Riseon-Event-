const TOKEN_KEY = "riseon_jwt_token";
const USERNAME_KEY = "riseon_owner_username";

let onUnauthorized = null;

export function setOnUnauthorized(cb) {
  onUnauthorized = cb;
}

export function getStoredToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function getStoredUsername() {
  return localStorage.getItem(USERNAME_KEY);
}

export function saveAuth(token, username) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USERNAME_KEY, username);
}

export function clearAuth() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USERNAME_KEY);
}

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function request(path, options = {}, skipUnauthorized = false) {
  const token = getStoredToken();
  const headers = {
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  let res;
  try {
    res = await fetch(path, { ...options, headers });
  } catch {
    throw new ApiError(
      "Cannot reach the server. Check your internet/Wi-Fi connection.",
      0
    );
  }

  if (res.status === 401 && !skipUnauthorized) {
    clearAuth();
    if (onUnauthorized) onUnauthorized();
  }

  if (res.status === 204) return null;

  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }

  if (!res.ok) {
    const detail =
      typeof data?.detail === "string"
        ? data.detail
        : Array.isArray(data?.detail)
          ? data.detail.map((d) => d.msg).join(", ")
          : `Request failed (${res.status})`;
    throw new ApiError(detail, res.status);
  }

  return data;
}

async function fetchBlob(path, options = {}) {
  const token = getStoredToken();
  const headers = { ...(options.headers || {}) };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  const res = await fetch(path, { ...options, headers });
  if (res.status === 401) {
    clearAuth();
    if (onUnauthorized) onUnauthorized();
  }
  if (!res.ok) {
    let msg = `Download failed (${res.status})`;
    try {
      const errJson = await res.json();
      if (typeof errJson?.detail === "string") msg = errJson.detail;
    } catch {
      // ignore non-json error
    }
    throw new ApiError(msg, res.status);
  }
  return await res.blob();
}

export const api = {
  login(username, password) {
    return request(
      "/api/auth/login",
      {
        method: "POST",
        body: JSON.stringify({ username, password }),
      },
      true
    );
  },

  updateCredentials(payload) {
    return request("/api/auth/credentials", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },

  getDashboard() {
    return request("/api/dashboard");
  },

  listBookings({ q = "", date = "", status = "" } = {}) {
    const params = new URLSearchParams();
    if (q.trim()) params.set("q", q.trim());
    if (date.trim()) params.set("date", date.trim());
    if (status) params.set("status", status);
    const qs = params.toString();
    return request(`/api/bookings${qs ? `?${qs}` : ""}`);
  },

  getBooking(id) {
    return request(`/api/bookings/${id}`);
  },

  createBooking(payload) {
    return request("/api/bookings", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  updateBooking(id, payload) {
    return request(`/api/bookings/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },

  deleteBooking(id) {
    return request(`/api/bookings/${id}`, { method: "DELETE" });
  },

  checkConflicts({ date, start, end, excludeId }) {
    const params = new URLSearchParams({ date, start, end });
    if (excludeId) params.set("exclude_id", String(excludeId));
    return request(`/api/bookings/conflicts?${params.toString()}`);
  },

  addPayment(bookingId, payload) {
    return request(`/api/bookings/${bookingId}/payments`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  deletePayment(paymentId) {
    return request(`/api/payments/${paymentId}`, { method: "DELETE" });
  },

  getCalendar(month) {
    return request(`/api/calendar?month=${encodeURIComponent(month)}`);
  },

  getAgreementDefaults(bookingId) {
    return request(`/api/bookings/${bookingId}/agreement/defaults`);
  },

  previewAgreementBlob(bookingId, payload) {
    return fetchBlob(`/api/bookings/${bookingId}/agreement/preview`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  saveAgreement(bookingId, payload) {
    return request(`/api/bookings/${bookingId}/agreement`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  listAgreements(bookingId) {
    return request(`/api/bookings/${bookingId}/agreements`);
  },

  downloadAgreementBlob(agreementId) {
    return fetchBlob(`/api/agreements/${agreementId}/pdf`);
  },

  downloadBackupBlob() {
    return fetchBlob("/api/backup");
  },

  getGoogleBackupStatus() {
    return request("/api/backup/google/status");
  },

  updateGoogleBackupSettings(payload) {
    return request("/api/backup/google/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },

  getGoogleAuthUrl() {
    return request("/api/backup/google/auth-url", { method: "POST" });
  },

  backupToGoogleNow() {
    return request("/api/backup/google/now", { method: "POST" });
  },

  disconnectGoogleDrive() {
    return request("/api/backup/google/disconnect", { method: "POST" });
  },

  listGoogleDriveFolders() {
    return request("/api/backup/google/folders");
  },

  createGoogleDriveFolder(name) {
    return request("/api/backup/google/folders", {
      method: "POST",
      body: JSON.stringify({ name }),
    });
  },

  listQuotations(q = "") {
    const qs = q.trim() ? `?q=${encodeURIComponent(q.trim())}` : "";
    return request(`/api/quotations${qs}`);
  },

  getQuotation(id) {
    return request(`/api/quotations/${id}`);
  },

  previewQuotationBlob(payload) {
    return fetchBlob("/api/quotations/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  createQuotation(payload) {
    return request("/api/quotations", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  updateQuotation(id, payload) {
    return request(`/api/quotations/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },

  deleteQuotation(id) {
    return request(`/api/quotations/${id}`, { method: "DELETE" });
  },

  downloadQuotationBlob(id) {
    return fetchBlob(`/api/quotations/${id}/pdf`);
  },
};
