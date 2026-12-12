import logging
import re

import httpx

from app.config import get_settings
from app.models import BookingStatus
from app.schemas import BookingSummaryResponse

logger = logging.getLogger(__name__)


def format_whatsapp_phone(phone: str | None) -> str | None:
    """Normalize a client phone number into E.164 digits (without leading '+')."""
    raw = (phone or "").strip()
    if not raw:
        return None
    has_plus = raw.startswith("+")
    digits = re.sub(r"\D", "", raw)
    if len(digits) < 7 or len(digits) > 15:
        return None
    if has_plus:
        return digits
    if len(digits) == 10:
        return f"91{digits}"
    if len(digits) == 11 and digits.startswith("0"):
        return f"91{digits[1:]}"
    return digits


def _format_inr(amount: float) -> str:
    val = round(float(amount or 0), 2)
    if val == int(val):
        return f"₹{int(val):,}"
    return f"₹{val:,.2f}"


def _format_date(d) -> str:
    return d.strftime("%d %b %Y")


def _format_time(t) -> str:
    return t.strftime("%I:%M %p").lstrip("0")


def build_booking_confirmation_text(booking: BookingSummaryResponse) -> str:
    """Format the WhatsApp booking confirmation message sent to clients."""
    lines = [
        "*Booking Confirmed - Riseon Event Planners* ✅",
        "",
        f"Hello *{booking.customer_name}*,",
        "Your event booking has been confirmed! Here are your details:",
        "",
        f"📋 *Booking No:* {booking.booking_no}",
        f"📅 *Date:* {_format_date(booking.event_date)}",
        f"⏰ *Time:* {_format_time(booking.start_time)} – {_format_time(booking.end_time)}",
        f"📍 *Venue:* {booking.location}",
        f"🎵 *Services:* {booking.services}",
        "",
        f"💰 *Total Amount:* {_format_inr(booking.total_amount)}",
    ]
    if float(booking.paid_amount or 0) > 0:
        lines.append(f"✅ *Advance Paid:* {_format_inr(booking.paid_amount)}")
    lines.append(f"📌 *Balance Due:* {_format_inr(booking.balance)}")
    lines.append("")
    lines.append("Thank you for choosing *Riseon Event Planners*! 🙏")
    return "\n".join(lines)


def send_booking_confirmation_whatsapp(
    booking: BookingSummaryResponse,
) -> tuple[str, str]:
    """
    Send booking confirmation via Meta WhatsApp Cloud API if configured.

    Returns (status, detail) where status is one of:
    'sent', 'failed', 'not_configured', or 'skipped'.
    """
    if booking.status == BookingStatus.CANCELLED:
        return ("skipped", "Cancelled booking does not send confirmation.")

    settings = get_settings()
    if not settings.whatsapp_enabled:
        return ("not_configured", "WhatsApp Cloud API credentials are not configured.")

    wa_phone = format_whatsapp_phone(booking.phone)
    if not wa_phone:
        return ("failed", "Client phone number could not be formatted for WhatsApp.")

    version = settings.whatsapp_api_version.strip() or "v21.0"
    phone_id = settings.whatsapp_phone_number_id.strip()
    token = settings.whatsapp_access_token.strip()
    url = f"https://graph.facebook.com/{version}/{phone_id}/messages"

    template_name = settings.whatsapp_template_name.strip()
    if template_name:
        template_lang = settings.whatsapp_template_lang.strip() or "en"
        template_obj: dict = {
            "name": template_name,
            "language": {"code": template_lang},
        }
        if template_name != "hello_world":
            template_obj["components"] = [
                {
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": booking.customer_name},
                        {"type": "text", "text": booking.booking_no},
                        {"type": "text", "text": _format_date(booking.event_date)},
                        {
                            "type": "text",
                            "text": f"{_format_time(booking.start_time)} - {_format_time(booking.end_time)}",
                        },
                        {"type": "text", "text": booking.location},
                        {"type": "text", "text": _format_inr(booking.total_amount)},
                        {"type": "text", "text": _format_inr(booking.balance)},
                    ],
                }
            ]
        payload = {
            "messaging_product": "whatsapp",
            "to": wa_phone,
            "type": "template",
            "template": template_obj,
        }
    else:
        payload = {
            "messaging_product": "whatsapp",
            "to": wa_phone,
            "type": "text",
            "text": {"body": build_booking_confirmation_text(booking)},
        }

    try:
        resp = httpx.post(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=5.0,
        )
        if 200 <= resp.status_code < 300:
            return ("sent", f"Sent to {wa_phone}")
        logger.warning(
            "WhatsApp Cloud API returned %s: %s",
            resp.status_code,
            resp.text[:300],
        )
        return ("failed", f"WhatsApp API error ({resp.status_code})")
    except Exception as exc:
        logger.warning("WhatsApp Cloud API request failed: %s", exc)
        return ("failed", str(exc))
