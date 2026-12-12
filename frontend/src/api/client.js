const TOKEN_KEY = "riseon_jwt_token";
const USERNAME_KEY = "riseon_owner_username";
const COOKIE_MAX_AGE = 60 * 60 * 24 * 365; // 1 year
const READ_CACHE = new Map();
const READ_CACHE_TS = new Map();

let onUnauthorized = null;

function readCookie(name) {
  try {
    const prefix = `${encodeURIComponent(name)}=`;
    const parts = document.cookie ? document.cookie.split("; ") : [];
    for (const part of parts) {
      if (part.startsWith(prefix)) {
        return decodeURIComponent(part.slice(prefix.length));
      }
    }
  } catch {
    // ignore
  }
  return null;
}

function writeCookie(name, value, maxAge) {
  try {
    const secure = window.location.protocol === "https:" ? "; Secure" : "";
    document.cookie = `${encodeURIComponent(name)}=${encodeURIComponent(value)}; max-age=${maxAge}; path=/; SameSite=Lax${secure}`;
  } catch {
    // ignore
  }
}

export function setOnUnauthorized(cb) {
  onUnauthorized = cb;
}

export function getStoredToken() {
  const ls = localStorage.getItem(TOKEN_KEY);
  if (ls) return ls;
  const ck = readCookie(TOKEN_KEY);
  if (ck) {
    localStorage.setItem(TOKEN_KEY, ck);
    return ck;
  }
  return null;
}

export function getStoredUsername() {
  const ls = localStorage.getItem(USERNAME_KEY);
  if (ls) return ls;
  const ck = readCookie(USERNAME_KEY);
  if (ck) {
    localStorage.setItem(USERNAME_KEY, ck);
    return ck;
  }
  return null;
}

export function saveAuth(token, username) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USERNAME_KEY, username);
  writeCookie(TOKEN_KEY, token, COOKIE_MAX_AGE);
  writeCookie(USERNAME_KEY, username, COOKIE_MAX_AGE);
}

const CACHE_STORAGE_KEY = "riseon_read_cache_v2";

function loadPersistedCacheMap() {
  try {
    const raw = localStorage.getItem(CACHE_STORAGE_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

function savePersistedCacheMap(mapObj) {
  try {
    localStorage.setItem(CACHE_STORAGE_KEY, JSON.stringify(mapObj));
  } catch {
    // ignore storage quota errors
  }
}

export function clearReadCache() {
  READ_CACHE.clear();
  READ_CACHE_TS.clear();
  try {
    localStorage.removeItem(CACHE_STORAGE_KEY);
    sessionStorage.removeItem("riseon_read_cache_v1");
  } catch {
    // ignore
  }
}

export function markReadCacheStale() {
  READ_CACHE_TS.clear();
}

export function invalidateQuotationsCache() {
  for (const key of Array.from(READ_CACHE.keys())) {
    if (key.startsWith("quotations:")) {
      READ_CACHE.delete(key);
      READ_CACHE_TS.delete(key);
    }
  }
  const existing = loadPersistedCacheMap();
  let changed = false;
  for (const key of Object.keys(existing)) {
    if (key.startsWith("quotations:")) {
      delete existing[key];
      changed = true;
    }
  }
  if (changed) {
    savePersistedCacheMap(existing);
  }
}

export function getCachedAge(key) {
  const ts = READ_CACHE_TS.get(key);
  return ts ? Date.now() - ts : Infinity;
}

export function getCachedData(key) {
  if (READ_CACHE.has(key)) return READ_CACHE.get(key);
  const parsed = loadPersistedCacheMap();
  if (parsed && key in parsed) {
    READ_CACHE.set(key, parsed[key]);
    return parsed[key];
  }
  return null;
}

export function setCachedData(key, value) {
  READ_CACHE.set(key, value);
  READ_CACHE_TS.set(key, Date.now());
  const existing = loadPersistedCacheMap();
  existing[key] = value;
  savePersistedCacheMap(existing);
}

export function patchBookingInCache(booking) {
  if (!booking || !booking.id) return;
  const bookingId = booking.id;
  setCachedData(`booking:${bookingId}`, booking);

  const list = getCachedData("bookings:||");
  if (Array.isArray(list)) {
    const idx = list.findIndex((item) => item.id === bookingId);
    const nextList =
      idx >= 0
        ? list.map((item) => (item.id === bookingId ? { ...item, ...booking } : item))
        : [booking, ...list];
    nextList.sort((a, b) => {
      if (a.event_date !== b.event_date) {
        return a.event_date > b.event_date ? -1 : 1;
      }
      if (a.start_time !== b.start_time) {
        return a.start_time < b.start_time ? -1 : 1;
      }
      return b.id - a.id;
    });
    const existing = loadPersistedCacheMap();
    READ_CACHE.set("bookings:||", nextList);
    existing["bookings:||"] = nextList;
    savePersistedCacheMap(existing);
  }

  const dash = getCachedData("dashboard");
  if (dash && Array.isArray(dash.upcoming_bookings)) {
    const nextUpcoming = dash.upcoming_bookings
      .map((item) => (item.id === bookingId ? { ...item, ...booking } : item))
      .filter((item) => item.status !== "Cancelled" && item.status !== "Completed");
    const nextDash = { ...dash, upcoming_bookings: nextUpcoming };
    READ_CACHE.set("dashboard", nextDash);
    const existing = loadPersistedCacheMap();
    existing.dashboard = nextDash;
    savePersistedCacheMap(existing);
  }
}

export function removeBookingFromCache(bookingId) {
  const numId = Number(bookingId);
  READ_CACHE.delete(`booking:${numId}`);
  READ_CACHE_TS.delete(`booking:${numId}`);
  const existing = loadPersistedCacheMap();
  delete existing[`booking:${numId}`];

  const list = getCachedData("bookings:||");
  if (Array.isArray(list)) {
    const nextList = list.filter((item) => item.id !== numId);
    READ_CACHE.set("bookings:||", nextList);
    existing["bookings:||"] = nextList;
  }

  const dash = getCachedData("dashboard");
  if (dash && Array.isArray(dash.upcoming_bookings)) {
    const nextDash = {
      ...dash,
      upcoming_bookings: dash.upcoming_bookings.filter((item) => item.id !== numId),
    };
    READ_CACHE.set("dashboard", nextDash);
    existing.dashboard = nextDash;
  }
  savePersistedCacheMap(existing);
}

export function clearAuth() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USERNAME_KEY);
  writeCookie(TOKEN_KEY, "", 0);
  writeCookie(USERNAME_KEY, "", 0);
  clearReadCache();
}

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

const DAILY_SYNC_PING_KEY = "riseon_daily_backup_ping_ts";

export function syncDailyBackupIfDue() {
  const token = getStoredToken();
  if (!token) return;
  try {
    const lastPing = Number(localStorage.getItem(DAILY_SYNC_PING_KEY) || "0");
    if (Date.now() - lastPing < 30 * 60 * 1000) return;
    localStorage.setItem(DAILY_SYNC_PING_KEY, String(Date.now()));
    void fetch("/api/backup/google/auto-sync", {
      method: "POST",
      keepalive: true,
      headers: {
        Authorization: `Bearer ${token}`,
      },
    }).catch(() => {});
  } catch {
    // ignore background sync failures
  }
}

async function request(path, options = {}, skipUnauthorized = false) {
  const method = (options.method || "GET").toUpperCase();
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

  if (res.ok && method !== "GET" && !skipUnauthorized) {
    markReadCacheStale();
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

  getBookingDetails(id) {
    return request(`/api/bookings/${id}/details`);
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
