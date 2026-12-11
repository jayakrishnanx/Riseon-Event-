export function formatINR(amount) {
  const num = Number(amount || 0);
  const rounded = Math.round(num * 100) / 100;
  return `₹${rounded.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
}

export function formatDate(isoDate) {
  if (!isoDate) return "";
  const parts = isoDate.split("-");
  if (parts.length !== 3) return isoDate;
  const dt = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
  if (Number.isNaN(dt.getTime())) return isoDate;
  return dt.toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

export function formatTime(timeStr) {
  if (!timeStr) return "";
  const parts = timeStr.split(":");
  if (parts.length < 2) return timeStr;
  const hour = parseInt(parts[0], 10);
  const minute = parts[1].padStart(2, "0");
  if (Number.isNaN(hour)) return timeStr;
  const period = hour >= 12 ? "PM" : "AM";
  const h12 = hour % 12 === 0 ? 12 : hour % 12;
  return `${h12}:${minute} ${period}`;
}

export function formatTimeInput(timeStr) {
  return (timeStr || "").slice(0, 5);
}

export function getTodayISO() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function getCurrentMonthYYYYMM() {
  return getTodayISO().slice(0, 7);
}

export function isValidPhone(phone) {
  const cleaned = (phone || "").trim();
  const digits = cleaned.replace(/\D/g, "");
  return (
    /^[+\d][\d\s\-()]{6,24}$/.test(cleaned) &&
    digits.length >= 7 &&
    digits.length <= 15
  );
}

export function isValidISODate(val) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test((val || "").trim())) return false;
  const [y, m, d] = val.split("-").map(Number);
  const dt = new Date(y, m - 1, d);
  return dt.getFullYear() === y && dt.getMonth() === m - 1 && dt.getDate() === d;
}

export function isValidHHMM(val) {
  return /^([01]\d|2[0-3]):[0-5]\d$/.test((val || "").trim());
}
