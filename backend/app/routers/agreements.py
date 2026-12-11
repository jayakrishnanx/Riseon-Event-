from datetime import datetime
from pathlib import Path
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status
from fastapi.responses import FileResponse
from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload

from app.auth import get_current_owner
from app.config import Settings, get_settings
from app.database import get_db
from app.models import Agreement, Booking, Owner
from app.schemas import AgreementFormRequest, AgreementResponse
from app.services.agreement_pdf import render_agreement_pdf_bytes
from app.services.bookings import calculate_paid_and_balance
from app.services.gdrive_backup import schedule_backup_after_change
from app.services.number_to_words import format_indian_currency


router = APIRouter(prefix="/api", tags=["Agreements"])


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


def _compute_duration_label(booking: Booking) -> str:
    start_dt = datetime.combine(booking.event_date, booking.start_time)
    end_dt = datetime.combine(booking.event_date, booking.end_time)
    minutes = int((end_dt - start_dt).total_seconds() // 60)
    if minutes <= 0:
        return "2 hours"
    hours, rem = divmod(minutes, 60)
    if hours and rem:
        return f"{hours} hours {rem} minutes"
    if hours == 1:
        return "1 hour"
    if hours > 1:
        return f"{hours} hours"
    return f"{rem} minutes"


def _build_default_form_data(booking: Booking, db: Session) -> dict:
    latest = (
        db.query(Agreement)
        .filter(Agreement.booking_id == booking.id)
        .order_by(Agreement.version.desc())
        .first()
    )
    if latest is not None and isinstance(latest.form_data, dict):
        return {
            "services_groups": latest.form_data.get("services_groups", []),
            "duration": latest.form_data.get("duration", _compute_duration_label(booking)),
            "payment_rows": latest.form_data.get("payment_rows", []),
            "client_provided_items": latest.form_data.get("client_provided_items", []),
            "travel_note": latest.form_data.get("travel_note", ""),
        }

    raw_services = [s.strip() for s in booking.services.split(",") if s.strip()]
    service_items = raw_services or ["8000W Foam Machine – Heavy Thickness Foam"]
    first_amt = format_indian_currency(float(booking.total_amount))

    return {
        "services_groups": [
            {
                "title": "FOAM PARTY & EVENT SERVICES",
                "items": service_items,
            },
            {
                "title": "SOUND SYSTEM – 10,000 WATTS",
                "items": [
                    "2 Dual Subwoofers",
                    "4 Line Array Tops",
                    "2 Cordless Microphones",
                ],
            },
        ],
        "duration": _compute_duration_label(booking),
        "payment_rows": [
            {
                "description": f"{booking.services} (including travel)",
                "amount": float(booking.total_amount),
            }
        ],
        "client_provided_items": [
            "Water supply required for operating the foam machine.",
            "Diesel for the generator.",
        ],
        "travel_note": (
            f"Travel charges for the agreed services are included in the ₹{first_amt} package amount. "
            "Generator diesel is not included."
        ),
    }


def _serialize_agreement(agreement: Agreement) -> AgreementResponse:
    return AgreementResponse(
        id=agreement.id,
        booking_id=agreement.booking_id,
        version=agreement.version,
        form_data=agreement.form_data,
        pdf_url=f"/api/agreements/{agreement.id}/pdf",
        created_at=agreement.created_at,
    )


def _render_for_booking(
    booking: Booking, payload: AgreementFormRequest, settings: Settings
) -> tuple[bytes, float, str, float, float]:
    paid_amount, _ = calculate_paid_and_balance(booking)
    pdf_bytes, computed_total, amount_in_words = render_agreement_pdf_bytes(
        letterhead_path=settings.resolved_letterhead_path,
        fixed_terms_path=settings.resolved_fixed_terms_path,
        fonts_dir=settings.resolved_fonts_dir,
        booking_no=booking.booking_no,
        customer_name=booking.customer_name,
        phone=booking.phone,
        event_date_display=booking.event_date.strftime("%d %b %Y"),
        venue=booking.location,
        services_groups=[g.model_dump() for g in payload.services_groups],
        duration=payload.duration,
        payment_rows=[r.model_dump() for r in payload.payment_rows],
        client_provided_items=payload.client_provided_items,
        travel_note=payload.travel_note,
        advance_paid=paid_amount,
    )
    remaining_balance = round(max(computed_total - paid_amount, 0.0), 2)
    return pdf_bytes, computed_total, amount_in_words, paid_amount, remaining_balance


@router.get("/bookings/{booking_id}/agreement/defaults")
def get_agreement_defaults(
    booking_id: int,
    db: Session = Depends(get_db),
    _owner: Owner = Depends(get_current_owner),
) -> dict:
    booking = _get_booking_or_404(db, booking_id)
    return _build_default_form_data(booking, db)


@router.post("/bookings/{booking_id}/agreement/preview")
def preview_agreement_pdf(
    booking_id: int,
    payload: AgreementFormRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _owner: Owner = Depends(get_current_owner),
):
    """Generate and return the Agreement PDF without saving a version."""
    booking = _get_booking_or_404(db, booking_id)
    pdf_bytes, _total, _words, _paid, _rem = _render_for_booking(
        booking, payload, settings
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{booking.booking_no}_Preview.pdf"'
        },
    )


@router.post(
    "/bookings/{booking_id}/agreement",
    response_model=AgreementResponse,
    status_code=status.HTTP_201_CREATED,
)
def save_agreement_version(
    booking_id: int,
    payload: AgreementFormRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _owner: Owner = Depends(get_current_owner),
) -> AgreementResponse:
    """Generate and save a new versioned Agreement PDF for the booking."""
    booking = _get_booking_or_404(db, booking_id)

    max_version = (
        db.query(func.max(Agreement.version))
        .filter(Agreement.booking_id == booking.id)
        .scalar()
    )
    next_version = (max_version or 0) + 1

    pdf_bytes, computed_total, amount_in_words, paid_amount, remaining_balance = (
        _render_for_booking(booking, payload, settings)
    )

    output_dir = settings.resolved_agreements_dir
    output_path = output_dir / f"{booking.booking_no}_v{next_version}.pdf"
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(pdf_bytes)
    except OSError:
        pass

    stored_form_data = {
        "services_groups": [g.model_dump() for g in payload.services_groups],
        "duration": payload.duration,
        "payment_rows": [r.model_dump() for r in payload.payment_rows],
        "client_provided_items": payload.client_provided_items,
        "travel_note": payload.travel_note,
        "total_amount": computed_total,
        "amount_in_words": amount_in_words,
        "advance_paid": paid_amount,
        "remaining_balance": remaining_balance,
        "client_name": booking.customer_name,
        "booking_no": booking.booking_no,
    }

    agreement = Agreement(
        booking_id=booking.id,
        version=next_version,
        form_data=stored_form_data,
        pdf_path=str(output_path),
    )
    db.add(agreement)
    db.commit()
    db.refresh(agreement)
    schedule_backup_after_change(background_tasks, db, settings)
    return _serialize_agreement(agreement)


@router.get("/bookings/{booking_id}/agreements", response_model=list[AgreementResponse])
def list_agreements(
    booking_id: int,
    db: Session = Depends(get_db),
    _owner: Owner = Depends(get_current_owner),
) -> list[AgreementResponse]:
    _get_booking_or_404(db, booking_id)
    agreements = (
        db.query(Agreement)
        .filter(Agreement.booking_id == booking_id)
        .order_by(Agreement.version.desc())
        .all()
    )
    return [_serialize_agreement(a) for a in agreements]


@router.get("/agreements/{agreement_id}/pdf")
def download_agreement_pdf(
    agreement_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _owner: Owner = Depends(get_current_owner),
):
    agreement = db.query(Agreement).filter(Agreement.id == agreement_id).first()
    if agreement is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agreement version not found",
        )
    booking = db.query(Booking).filter(Booking.id == agreement.booking_id).first()
    prefix = booking.booking_no if booking else f"Booking_{agreement.booking_id}"
    filename = f"{prefix}_Agreement_v{agreement.version}.pdf"
    pdf_path = Path(agreement.pdf_path)
    if pdf_path.exists():
        return FileResponse(
            path=str(pdf_path),
            media_type="application/pdf",
            filename=filename,
        )

    # Serverless/ephemeral hosts do not keep local files across invocations; rebuild from saved data.
    if booking is None or not isinstance(agreement.form_data, dict):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agreement PDF file not found",
        )
    saved = agreement.form_data
    advance_paid = saved.get("advance_paid")
    if advance_paid is None:
        advance_paid, _ = calculate_paid_and_balance(booking)
    pdf_bytes, _, _ = render_agreement_pdf_bytes(
        letterhead_path=settings.resolved_letterhead_path,
        fixed_terms_path=settings.resolved_fixed_terms_path,
        fonts_dir=settings.resolved_fonts_dir,
        booking_no=booking.booking_no,
        customer_name=booking.customer_name,
        phone=booking.phone,
        event_date_display=booking.event_date.strftime("%d %b %Y"),
        venue=booking.location,
        services_groups=saved.get("services_groups", []),
        duration=saved.get("duration", ""),
        payment_rows=saved.get("payment_rows", []),
        client_provided_items=saved.get("client_provided_items", []),
        travel_note=saved.get("travel_note", ""),
        advance_paid=float(advance_paid),
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
