from calendar import monthrange
from datetime import date
from fastapi import APIRouter, Depends

from app.auth import get_current_owner
from app.models import BookingStatus
from app.schemas import DashboardResponse
from app.services.bookings import calculate_paid_and_balance, serialize_booking_summary
from app.services.storage import StorageBackend, get_store


router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])


def build_dashboard_response(store: StorageBackend) -> DashboardResponse:
    """Compute monthly and overall booking metrics plus top 5 upcoming events."""
    today = date.today()
    month_start = date(today.year, today.month, 1)
    month_end = date(today.year, today.month, monthrange(today.year, today.month)[1])

    all_bookings = store.list_all_bookings()

    month_count = 0
    month_cancelled = 0
    month_total = 0.0
    month_paid = 0.0
    month_balance = 0.0

    overall_count = 0
    overall_total = 0.0
    overall_paid = 0.0
    overall_balance = 0.0

    upcoming = []

    for b in all_bookings:
        is_this_month = month_start <= b.event_date <= month_end
        if b.status == BookingStatus.CANCELLED.value:
            if is_this_month:
                month_cancelled += 1
            continue

        paid, balance = calculate_paid_and_balance(b)
        total = float(b.total_amount)

        overall_count += 1
        overall_total += total
        overall_paid += paid
        overall_balance += balance

        if is_this_month:
            month_count += 1
            month_paid += paid
            if b.status == BookingStatus.COMPLETED.value:
                month_total += total
            else:
                month_balance += balance

        if b.status == BookingStatus.CONFIRMED.value and b.event_date >= today:
            upcoming.append(b)

    upcoming.sort(key=lambda b: (b.event_date, b.start_time, b.id))

    return DashboardResponse(
        current_month=today.strftime("%Y-%m"),
        month_label=today.strftime("%B %Y"),
        month_bookings_count=month_count,
        month_cancelled_count=month_cancelled,
        month_total_amount=round(month_total, 2),
        month_paid_amount=round(month_paid, 2),
        month_balance=round(month_balance, 2),
        overall_bookings_count=overall_count,
        overall_total_amount=round(overall_total, 2),
        overall_paid_amount=round(overall_paid, 2),
        overall_balance=round(overall_balance, 2),
        upcoming_bookings=[serialize_booking_summary(b) for b in upcoming[:5]],
    )


@router.get("", response_model=DashboardResponse)
def get_dashboard(
    store: StorageBackend = Depends(get_store),
    _owner=Depends(get_current_owner),
) -> DashboardResponse:
    return build_dashboard_response(store)
