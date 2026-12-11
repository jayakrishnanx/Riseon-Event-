from calendar import monthrange
from datetime import date
import re
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.auth import get_current_owner
from app.models import BookingStatus
from app.schemas import CalendarDateMarker, CalendarResponse
from app.services.bookings import serialize_booking_summary
from app.services.storage import StorageBackend, get_store


router = APIRouter(prefix="/api/calendar", tags=["Calendar"])

MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


@router.get("", response_model=CalendarResponse)
def get_month_calendar(
    month: str = Query(..., description="Month in YYYY-MM format"),
    store: StorageBackend = Depends(get_store),
    _owner=Depends(get_current_owner),
) -> CalendarResponse:
    if not MONTH_RE.match(month):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Month must be in YYYY-MM format",
        )

    year_str, month_str = month.split("-")
    year = int(year_str)
    month_num = int(month_str)
    last_day = monthrange(year, month_num)[1]
    start_date = date(year, month_num, 1)
    end_date = date(year, month_num, last_day)

    bookings = store.list_bookings_in_date_range(start_date, end_date)

    marked_dates: dict[str, CalendarDateMarker] = {}
    for booking in bookings:
        key = booking.event_date.isoformat()
        booking_status = BookingStatus(booking.status)
        if key not in marked_dates:
            marked_dates[key] = CalendarDateMarker(count=1, statuses=[booking_status])
        else:
            marked_dates[key].count += 1
            if booking_status not in marked_dates[key].statuses:
                marked_dates[key].statuses.append(booking_status)

    return CalendarResponse(
        month=month,
        marked_dates=marked_dates,
        bookings=[serialize_booking_summary(b) for b in bookings],
    )
