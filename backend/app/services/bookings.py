from datetime import date, time
import uuid
from sqlalchemy import or_
from sqlalchemy.orm import Session, selectinload

from app.models import Booking, BookingStatus, Payment
from app.schemas import BookingSummaryResponse


def calculate_paid_and_balance(booking: Booking) -> tuple[float, float]:
    """Calculate total paid and remaining balance dynamically from payment rows."""
    paid = round(sum(float(p.amount) for p in booking.payments), 2)
    balance = round(float(booking.total_amount) - paid, 2)
    return paid, balance


def serialize_booking_summary(booking: Booking) -> BookingSummaryResponse:
    paid_amount, balance = calculate_paid_and_balance(booking)
    return BookingSummaryResponse(
        id=booking.id,
        booking_no=booking.booking_no,
        customer_name=booking.customer_name,
        phone=booking.phone,
        event_date=booking.event_date,
        start_time=booking.start_time,
        end_time=booking.end_time,
        location=booking.location,
        services=booking.services,
        total_amount=float(booking.total_amount),
        paid_amount=paid_amount,
        balance=balance,
        status=BookingStatus(booking.status),
        light_sound_team_name=booking.light_sound_team_name,
        dj_artist_name=booking.dj_artist_name,
        workers_names=booking.workers_names,
        notes=booking.notes,
        created_at=booking.created_at,
    )


def find_conflicting_bookings(
    db: Session,
    event_date: date,
    start_time: time,
    end_time: time,
    exclude_id: int | None = None,
) -> list[Booking]:
    """Find non-cancelled bookings on the same date with overlapping time."""
    query = (
        db.query(Booking)
        .options(selectinload(Booking.payments))
        .filter(
            Booking.event_date == event_date,
            Booking.status != BookingStatus.CANCELLED.value,
            Booking.start_time < end_time,
            Booking.end_time > start_time,
        )
    )
    if exclude_id is not None:
        query = query.filter(Booking.id != exclude_id)

    return query.order_by(Booking.start_time.asc(), Booking.id.asc()).all()


def list_bookings_filtered(
    db: Session,
    q: str | None = None,
    event_date: date | None = None,
    status: BookingStatus | None = None,
) -> list[Booking]:
    query = db.query(Booking).options(selectinload(Booking.payments))

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Booking.customer_name.ilike(pattern),
                Booking.phone.ilike(pattern),
                Booking.booking_no.ilike(pattern),
                Booking.location.ilike(pattern),
            )
        )

    if event_date is not None:
        query = query.filter(Booking.event_date == event_date)

    if status is not None:
        query = query.filter(Booking.status == status.value)

    return query.order_by(
        Booking.event_date.desc(), Booking.start_time.asc(), Booking.id.desc()
    ).all()


def create_booking_with_advance(
    db: Session,
    *,
    customer_name: str,
    phone: str,
    event_date: date,
    start_time: time,
    end_time: time,
    location: str,
    services: str,
    total_amount: float,
    status: BookingStatus,
    light_sound_team_name: str | None,
    dj_artist_name: str | None,
    workers_names: str | None,
    notes: str | None,
    advance_amount: float,
    advance_method: str,
    advance_paid_on: date | None,
    advance_note: str | None,
) -> Booking:
    booking = Booking(
        booking_no=f"TMP-{uuid.uuid4().hex[:12]}",
        customer_name=customer_name,
        phone=phone,
        event_date=event_date,
        start_time=start_time,
        end_time=end_time,
        location=location,
        services=services,
        total_amount=round(total_amount, 2),
        status=status.value,
        light_sound_team_name=light_sound_team_name,
        dj_artist_name=dj_artist_name,
        workers_names=workers_names,
        notes=notes,
    )
    db.add(booking)
    db.flush()

    booking.booking_no = f"BK-{booking.id:04d}"

    if advance_amount > 0:
        payment = Payment(
            booking_id=booking.id,
            amount=round(advance_amount, 2),
            method=advance_method,
            paid_on=advance_paid_on or date.today(),
            note=(advance_note or "Advance payment").strip(),
        )
        db.add(payment)

    db.commit()
    return (
        db.query(Booking)
        .options(selectinload(Booking.payments))
        .filter(Booking.id == booking.id)
        .one()
    )
