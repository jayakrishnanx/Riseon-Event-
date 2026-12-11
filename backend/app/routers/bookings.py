from datetime import date, time
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, selectinload

from app.auth import get_current_owner
from app.config import Settings, get_settings
from app.database import get_db
from app.models import Booking, BookingStatus, Owner, Payment
from app.schemas import (
    BookingCreate,
    BookingDetailResponse,
    BookingSummaryResponse,
    BookingUpdate,
    ConflictCheckResponse,
    PaymentCreate,
    PaymentResponse,
)
from app.services.bookings import (
    create_booking_with_advance,
    find_conflicting_bookings,
    list_bookings_filtered,
    serialize_booking_summary,
)
from app.services.gdrive_backup import schedule_backup_after_change


router = APIRouter(prefix="/api", tags=["Bookings & Payments"])


def _get_booking_or_404(db: Session, booking_id: int) -> Booking:
    booking = (
        db.query(Booking)
        .options(selectinload(Booking.payments))
        .filter(Booking.id == booking_id)
        .first()
    )
    if booking is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Booking not found",
        )
    return booking


@router.get("/bookings/conflicts", response_model=ConflictCheckResponse)
def check_booking_conflicts(
    date_param: date = Query(..., alias="date"),
    start: time = Query(...),
    end: time = Query(...),
    exclude_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _owner: Owner = Depends(get_current_owner),
) -> ConflictCheckResponse:
    if end <= start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="End time must be after start time",
        )
    conflicts = find_conflicting_bookings(
        db=db,
        event_date=date_param,
        start_time=start,
        end_time=end,
        exclude_id=exclude_id,
    )
    return ConflictCheckResponse(
        has_conflict=len(conflicts) > 0,
        conflicts=[serialize_booking_summary(b) for b in conflicts],
    )


@router.get("/bookings", response_model=list[BookingSummaryResponse])
def list_bookings(
    q: str | None = Query(default=None),
    date_param: date | None = Query(default=None, alias="date"),
    status_param: BookingStatus | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    _owner: Owner = Depends(get_current_owner),
) -> list[BookingSummaryResponse]:
    bookings = list_bookings_filtered(db, q=q, event_date=date_param, status=status_param)
    return [serialize_booking_summary(b) for b in bookings]


@router.post("/bookings", response_model=BookingDetailResponse, status_code=status.HTTP_201_CREATED)
def create_booking(
    payload: BookingCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _owner: Owner = Depends(get_current_owner),
) -> BookingDetailResponse:
    booking = create_booking_with_advance(
        db,
        customer_name=payload.customer_name,
        phone=payload.phone,
        event_date=payload.event_date,
        start_time=payload.start_time,
        end_time=payload.end_time,
        location=payload.location,
        services=payload.services,
        total_amount=payload.total_amount,
        status=payload.status,
        light_sound_team_name=payload.light_sound_team_name,
        dj_artist_name=payload.dj_artist_name,
        workers_names=payload.workers_names,
        notes=payload.notes,
        advance_amount=payload.advance_amount,
        advance_method=payload.advance_method.value,
        advance_paid_on=payload.advance_paid_on,
        advance_note=payload.advance_note,
    )
    schedule_backup_after_change(background_tasks, db, settings)
    summary = serialize_booking_summary(booking)
    return BookingDetailResponse(
        **summary.model_dump(),
        payments=[PaymentResponse.model_validate(p) for p in booking.payments],
    )


@router.get("/bookings/{booking_id}", response_model=BookingDetailResponse)
def get_booking(
    booking_id: int,
    db: Session = Depends(get_db),
    _owner: Owner = Depends(get_current_owner),
) -> BookingDetailResponse:
    booking = _get_booking_or_404(db, booking_id)
    summary = serialize_booking_summary(booking)
    return BookingDetailResponse(
        **summary.model_dump(),
        payments=[PaymentResponse.model_validate(p) for p in booking.payments],
    )


@router.put("/bookings/{booking_id}", response_model=BookingDetailResponse)
def update_booking(
    booking_id: int,
    payload: BookingUpdate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _owner: Owner = Depends(get_current_owner),
) -> BookingDetailResponse:
    booking = _get_booking_or_404(db, booking_id)
    updates = payload.model_dump(exclude_unset=True)

    new_start = updates.get("start_time", booking.start_time)
    new_end = updates.get("end_time", booking.end_time)
    if new_end <= new_start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="End time must be after start time",
        )

    for field, value in updates.items():
        if field == "status" and isinstance(value, BookingStatus):
            setattr(booking, field, value.value)
        elif field == "total_amount" and value is not None:
            setattr(booking, field, round(float(value), 2))
        else:
            setattr(booking, field, value)

    db.commit()
    schedule_backup_after_change(background_tasks, db, settings)
    booking = _get_booking_or_404(db, booking_id)
    summary = serialize_booking_summary(booking)
    return BookingDetailResponse(
        **summary.model_dump(),
        payments=[PaymentResponse.model_validate(p) for p in booking.payments],
    )


@router.delete("/bookings/{booking_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_booking(
    booking_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _owner: Owner = Depends(get_current_owner),
) -> None:
    booking = _get_booking_or_404(db, booking_id)
    db.delete(booking)
    db.commit()
    schedule_backup_after_change(background_tasks, db, settings)


@router.get("/bookings/{booking_id}/payments", response_model=list[PaymentResponse])
def list_booking_payments(
    booking_id: int,
    db: Session = Depends(get_db),
    _owner: Owner = Depends(get_current_owner),
) -> list[PaymentResponse]:
    booking = _get_booking_or_404(db, booking_id)
    return [PaymentResponse.model_validate(p) for p in booking.payments]


@router.post(
    "/bookings/{booking_id}/payments",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_booking_payment(
    booking_id: int,
    payload: PaymentCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _owner: Owner = Depends(get_current_owner),
) -> PaymentResponse:
    booking = _get_booking_or_404(db, booking_id)
    payment = Payment(
        booking_id=booking.id,
        amount=round(payload.amount, 2),
        method=payload.method.value,
        paid_on=payload.paid_on,
        note=payload.note,
    )
    db.add(payment)
    db.commit()
    db.refresh(payment)
    schedule_backup_after_change(background_tasks, db, settings)
    return PaymentResponse.model_validate(payment)


@router.delete("/payments/{payment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_payment(
    payment_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _owner: Owner = Depends(get_current_owner),
) -> None:
    payment = db.query(Payment).filter(Payment.id == payment_id).first()
    if payment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment not found",
        )
    db.delete(payment)
    db.commit()
    schedule_backup_after_change(background_tasks, db, settings)
