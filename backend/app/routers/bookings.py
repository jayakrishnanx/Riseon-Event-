from datetime import date, datetime, time, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.auth import get_current_owner
from app.models import BookingStatus
from app.schemas import (
    AgreementResponse,
    BookingCreate,
    BookingDetailResponse,
    BookingFullDetailResponse,
    BookingSummaryResponse,
    BookingUpdate,
    ConflictCheckResponse,
    PaymentCreate,
    PaymentMethod,
    PaymentResponse,
)
from app.services.bookings import serialize_booking_summary
from app.services.storage import StorageBackend, get_store
from app.services.whatsapp import send_booking_confirmation_whatsapp


router = APIRouter(prefix="/api", tags=["Bookings & Payments"])


def _get_booking_or_404(store: StorageBackend, booking_id: int):
    booking = store.get_booking(booking_id)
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
    store: StorageBackend = Depends(get_store),
    _owner=Depends(get_current_owner),
) -> ConflictCheckResponse:
    if end <= start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="End time must be after start time",
        )
    conflicts = store.find_conflicting_bookings(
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
    store: StorageBackend = Depends(get_store),
    _owner=Depends(get_current_owner),
) -> list[BookingSummaryResponse]:
    bookings = store.list_bookings(q=q, event_date=date_param, status=status_param)
    return [serialize_booking_summary(b) for b in bookings]


@router.post("/bookings", response_model=BookingDetailResponse, status_code=status.HTTP_201_CREATED)
def create_booking(
    payload: BookingCreate,
    store: StorageBackend = Depends(get_store),
    _owner=Depends(get_current_owner),
) -> BookingDetailResponse:
    booking = store.create_booking(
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
    if payload.quotation_id is not None:
        quotation = store.get_quotation(payload.quotation_id)
        if quotation is not None and quotation.booking_id is None:
            store.update_quotation(
                quotation.id,
                {
                    "booking_id": booking.id,
                    "converted_at": datetime.now(timezone.utc),
                },
            )
    summary = serialize_booking_summary(booking)
    wa_status, wa_detail = send_booking_confirmation_whatsapp(summary)
    return BookingDetailResponse(
        **summary.model_dump(),
        payments=[PaymentResponse.model_validate(p) for p in booking.payments],
        whatsapp_status=wa_status,
        whatsapp_detail=wa_detail,
    )


@router.get("/bookings/{booking_id}", response_model=BookingDetailResponse)
def get_booking(
    booking_id: int,
    store: StorageBackend = Depends(get_store),
    _owner=Depends(get_current_owner),
) -> BookingDetailResponse:
    booking = _get_booking_or_404(store, booking_id)
    summary = serialize_booking_summary(booking)
    wa_status, wa_detail = send_booking_confirmation_whatsapp(summary)
    return BookingDetailResponse(
        **summary.model_dump(),
        payments=[PaymentResponse.model_validate(p) for p in booking.payments],
        whatsapp_status=wa_status,
        whatsapp_detail=wa_detail,
    )


@router.get("/bookings/{booking_id}/details", response_model=BookingFullDetailResponse)
def get_booking_full_details(
    booking_id: int,
    store: StorageBackend = Depends(get_store),
    _owner=Depends(get_current_owner),
) -> BookingFullDetailResponse:
    booking, agreements = store.get_booking_with_agreements(booking_id)
    if booking is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Booking not found",
        )
    summary = serialize_booking_summary(booking)
    return BookingFullDetailResponse(
        **summary.model_dump(),
        payments=[PaymentResponse.model_validate(p) for p in booking.payments],
        agreements=[
            AgreementResponse(
                id=a.id,
                booking_id=a.booking_id,
                version=a.version,
                form_data=a.form_data,
                pdf_url=f"/api/agreements/{a.id}/pdf",
                created_at=a.created_at,
            )
            for a in agreements
        ],
    )


@router.put("/bookings/{booking_id}", response_model=BookingDetailResponse)
def update_booking(
    booking_id: int,
    payload: BookingUpdate,
    store: StorageBackend = Depends(get_store),
    _owner=Depends(get_current_owner),
) -> BookingDetailResponse:
    raw_updates = payload.model_dump(exclude_unset=True)
    settle_balance = bool(raw_updates.pop("settle_balance", False))
    advance_amount_raw = raw_updates.pop("advance_amount", None)
    advance_method_raw = raw_updates.pop("advance_method", None)
    advance_amount = (
        round(float(advance_amount_raw), 2)
        if advance_amount_raw is not None
        else None
    )
    advance_method = (
        advance_method_raw.value
        if isinstance(advance_method_raw, PaymentMethod)
        else advance_method_raw
    )

    cleaned_updates = {}
    for field, value in raw_updates.items():
        if field == "status" and isinstance(value, BookingStatus):
            cleaned_updates[field] = value.value
        elif field == "total_amount" and value is not None:
            cleaned_updates[field] = round(float(value), 2)
        else:
            cleaned_updates[field] = value

    try:
        booking = store.update_booking(
            booking_id,
            cleaned_updates,
            settle_balance=settle_balance,
            advance_amount=advance_amount,
            advance_method=advance_method,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    if booking is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Booking not found",
        )
    summary = serialize_booking_summary(booking)
    wa_status, wa_detail = send_booking_confirmation_whatsapp(summary)
    return BookingDetailResponse(
        **summary.model_dump(),
        payments=[PaymentResponse.model_validate(p) for p in booking.payments],
        whatsapp_status=wa_status,
        whatsapp_detail=wa_detail,
    )


@router.delete("/bookings/{booking_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_booking(
    booking_id: int,
    store: StorageBackend = Depends(get_store),
    _owner=Depends(get_current_owner),
) -> None:
    if not store.delete_booking(booking_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Booking not found",
        )


@router.get("/bookings/{booking_id}/payments", response_model=list[PaymentResponse])
def list_booking_payments(
    booking_id: int,
    store: StorageBackend = Depends(get_store),
    _owner=Depends(get_current_owner),
) -> list[PaymentResponse]:
    booking = _get_booking_or_404(store, booking_id)
    return [PaymentResponse.model_validate(p) for p in booking.payments]


@router.post(
    "/bookings/{booking_id}/payments",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_booking_payment(
    booking_id: int,
    payload: PaymentCreate,
    store: StorageBackend = Depends(get_store),
    _owner=Depends(get_current_owner),
) -> PaymentResponse:
    if not store.booking_exists(booking_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Booking not found",
        )
    payment = store.add_payment(
        booking_id,
        amount=round(payload.amount, 2),
        method=payload.method.value,
        paid_on=payload.paid_on,
        note=payload.note,
    )
    return PaymentResponse.model_validate(payment)


@router.delete("/payments/{payment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_payment(
    payment_id: int,
    store: StorageBackend = Depends(get_store),
    _owner=Depends(get_current_owner),
) -> None:
    deleted = store.delete_payment(payment_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment not found",
        )
