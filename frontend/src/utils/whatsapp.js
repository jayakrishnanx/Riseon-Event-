import { formatDate, formatINR, formatTime } from "./format.js";

/**
 * Normalize a client phone number into digits suitable for wa.me links.
 * Defaults 10-digit Indian numbers (or 11-digit 0-prefixed numbers) to country code 91.
 */
export function formatWhatsAppPhone(phone) {
  const raw = (phone || "").trim();
  if (!raw) return null;
  const hasPlus = raw.startsWith("+");
  const digits = raw.replace(/\D/g, "");
  if (digits.length < 7 || digits.length > 15) return null;
  if (hasPlus) return digits;
  if (digits.length === 10) return `91${digits}`;
  if (digits.length === 11 && digits.startsWith("0")) {
    return `91${digits.slice(1)}`;
  }
  return digits;
}

export function buildBookingConfirmationMessage(booking) {
  const total = Number(booking.total_amount || 0);
  const paid = Number(booking.paid_amount || 0);
  const balance = Math.max(0, Number(booking.balance ?? total - paid));

  const lines = [
    `*Booking Confirmed - Riseon Event Planners* ✅`,
    ``,
    `Hello *${booking.customer_name}*,`,
    `Your event booking has been confirmed! Here are your details:`,
    ``,
    `📋 *Booking No:* ${booking.booking_no}`,
    `📅 *Date:* ${formatDate(booking.event_date)}`,
    `⏰ *Time:* ${formatTime(booking.start_time)} – ${formatTime(booking.end_time)}`,
    `📍 *Venue:* ${booking.location}`,
    `🎵 *Services:* ${booking.services}`,
    ``,
    `💰 *Total Amount:* ${formatINR(total)}`,
  ];

  if (paid > 0) {
    lines.push(`✅ *Advance Paid:* ${formatINR(paid)}`);
  }
  lines.push(`📌 *Balance Due:* ${formatINR(balance)}`);
  lines.push(``);
  lines.push(`Thank you for choosing *Riseon Event Planners*! 🙏`);

  return lines.join("\n");
}

function isMobileDevice() {
  if (typeof navigator === "undefined" || typeof window === "undefined") {
    return false;
  }
  const ua = navigator.userAgent || "";
  if (/Android|iPhone|iPad|iPod|Mobile/i.test(ua)) {
    return true;
  }
  return (
    typeof window.matchMedia === "function" &&
    (window.matchMedia("(max-width: 768px)").matches ||
      window.matchMedia("(pointer: coarse)").matches)
  );
}

export function openWhatsAppConfirmation(
  booking,
  { allowRedirectFallback = true } = {}
) {
  const waPhone = formatWhatsAppPhone(booking?.phone);
  if (!waPhone) return "invalid";
  const text = buildBookingConfirmationMessage(booking);
  const encodedText = encodeURIComponent(text);

  if (isMobileDevice()) {
    const appUrl = `whatsapp://send?phone=${waPhone}&text=${encodedText}`;
    window.location.href = appUrl;
    return "opened";
  }

  const webUrl = `https://wa.me/${waPhone}?text=${encodedText}`;
  const win = window.open(webUrl, "_blank", "noopener,noreferrer");
  if (win) return "opened";
  if (allowRedirectFallback) {
    window.location.assign(webUrl);
    return "opened";
  }
  return "blocked";
}
