from calendar import monthrange
from datetime import date
import re
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, selectinload

from app.auth import get_current_owner
from app.database import get_db
from app.models import Booking, BookingStatus, Owner
from app.schemas import CalendarDateMarker, CalendarResponse
from app.services.bookings import serialize_booking_summary


router = APIRouter(prefix="/api/calendar", tags=["Calendar"])

MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


@router.get("", response_model=CalendarResponse)
def get_month_calendar(
    month: str = Query(..., description="Month in YYYY-MM format"),
    db: Session = Depends(get_db),
    _owner: Owner = Depends(get_current_owner),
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

    bookings = (
        db.query(Booking)
        .options(selectinload(Booking.payments))
        .filter(Booking.event_date >= start_date, Booking.event_date <= end_date)
        .order_by(Booking.event_date.asc(), Booking.start_time.asc(), Booking.id.asc())
        .all()
    )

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
