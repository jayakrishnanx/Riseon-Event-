from pathlib import Path
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse

from app.auth import get_current_owner
from app.config import Settings, get_settings
from app.schemas import QuotationFormRequest, QuotationResponse
from app.services.gdrive_backup import schedule_backup_after_change
from app.services.quotation_pdf import render_quotation_pdf_bytes
from app.services.storage import StorageBackend, get_store


router = APIRouter(prefix="/api/quotations", tags=["Quotations"])


def _serialize_quotation(q) -> QuotationResponse:
    return QuotationResponse(
        id=q.id,
        quotation_no=q.quotation_no,
        booking_id=q.booking_id,
        to_name=q.to_name,
        from_name=q.from_name,
        sections=q.sections,
        total_label=q.total_label,
        total_amount=float(q.total_amount),
        note=q.note,
        pdf_url=f"/api/quotations/{q.id}/pdf",
        created_at=q.created_at,
    )


def _get_quotation_or_404(store: StorageBackend, quotation_id: int):
    q = store.get_quotation(quotation_id)
    if q is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Quotation not found",
        )
    return q


def _render_quotation(payload: QuotationFormRequest, settings: Settings) -> bytes:
    return render_quotation_pdf_bytes(
        letterhead_path=settings.resolved_letterhead_path,
        fonts_dir=settings.resolved_fonts_dir,
        to_name=payload.to_name,
        from_name=payload.from_name,
        sections=[s.model_dump() for s in payload.sections],
        total_label=payload.total_label,
        total_amount=payload.total_amount,
        note=payload.note,
    )


@router.get("", response_model=list[QuotationResponse])
def list_quotations(
    q: str | None = Query(default=None),
    store: StorageBackend = Depends(get_store),
    _owner=Depends(get_current_owner),
) -> list[QuotationResponse]:
    items = store.list_quotations(q=q)
    return [_serialize_quotation(item) for item in items]


@router.post("/preview")
def preview_quotation_pdf(
    payload: QuotationFormRequest,
    settings: Settings = Depends(get_settings),
    _owner=Depends(get_current_owner),
):
    pdf_bytes = _render_quotation(payload, settings)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="Quotation_Preview.pdf"'},
    )


@router.post("", response_model=QuotationResponse, status_code=status.HTTP_201_CREATED)
def create_quotation(
    payload: QuotationFormRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    store: StorageBackend = Depends(get_store),
    settings: Settings = Depends(get_settings),
    _owner=Depends(get_current_owner),
) -> QuotationResponse:
    if payload.booking_id is not None:
        booking = store.get_booking(payload.booking_id)
        if booking is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Linked booking not found",
            )

    pdf_bytes = _render_quotation(payload, settings)
    output_dir = settings.resolved_agreements_dir / "quotations"

    def _resolve_pdf_path(quotation_no: str) -> str:
        output_path = output_dir / f"{quotation_no}.pdf"
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(pdf_bytes)
        except OSError:
            pass
        return str(output_path)

    quotation = store.create_quotation(
        booking_id=payload.booking_id,
        to_name=payload.to_name,
        from_name=payload.from_name,
        sections=[s.model_dump() for s in payload.sections],
        total_label=payload.total_label,
        total_amount=round(float(payload.total_amount), 2),
        note=payload.note,
        pdf_path="TEMP",
        resolve_pdf_path=_resolve_pdf_path,
    )
    schedule_backup_after_change(
        background_tasks,
        store,
        settings,
        defer=(request.headers.get("x-defer-backup") == "1"),
    )
    return _serialize_quotation(quotation)


@router.get("/{quotation_id}", response_model=QuotationResponse)
def get_quotation(
    quotation_id: int,
    store: StorageBackend = Depends(get_store),
    _owner=Depends(get_current_owner),
) -> QuotationResponse:
    return _serialize_quotation(_get_quotation_or_404(store, quotation_id))


@router.put("/{quotation_id}", response_model=QuotationResponse)
def update_quotation(
    quotation_id: int,
    payload: QuotationFormRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    store: StorageBackend = Depends(get_store),
    settings: Settings = Depends(get_settings),
    _owner=Depends(get_current_owner),
) -> QuotationResponse:
    quotation = _get_quotation_or_404(store, quotation_id)
    pdf_bytes = _render_quotation(payload, settings)

    output_dir = settings.resolved_agreements_dir / "quotations"
    output_path = output_dir / f"{quotation.quotation_no}.pdf"
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(pdf_bytes)
    except OSError:
        pass

    quotation = store.update_quotation(
        quotation_id,
        {
            "booking_id": payload.booking_id,
            "to_name": payload.to_name,
            "from_name": payload.from_name,
            "sections": [s.model_dump() for s in payload.sections],
            "total_label": payload.total_label,
            "total_amount": round(float(payload.total_amount), 2),
            "note": payload.note,
            "pdf_path": str(output_path),
        },
    )
    schedule_backup_after_change(
        background_tasks,
        store,
        settings,
        defer=(request.headers.get("x-defer-backup") == "1"),
    )
    return _serialize_quotation(quotation)


@router.delete("/{quotation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_quotation(
    quotation_id: int,
    request: Request,
    background_tasks: BackgroundTasks,
    store: StorageBackend = Depends(get_store),
    settings: Settings = Depends(get_settings),
    _owner=Depends(get_current_owner),
) -> None:
    quotation = store.delete_quotation(quotation_id)
    if quotation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Quotation not found",
        )
    Path(quotation.pdf_path).unlink(missing_ok=True)
    schedule_backup_after_change(
        background_tasks,
        store,
        settings,
        defer=(request.headers.get("x-defer-backup") == "1"),
    )


@router.get("/{quotation_id}/pdf")
def download_quotation_pdf(
    quotation_id: int,
    store: StorageBackend = Depends(get_store),
    settings: Settings = Depends(get_settings),
    _owner=Depends(get_current_owner),
):
    quotation = _get_quotation_or_404(store, quotation_id)
    filename = f"{quotation.quotation_no}_{quotation.to_name.replace(' ', '_')}.pdf"
    pdf_path = Path(quotation.pdf_path)
    if pdf_path.exists():
        return FileResponse(
            path=str(pdf_path),
            media_type="application/pdf",
            filename=filename,
        )

    pdf_bytes = render_quotation_pdf_bytes(
        letterhead_path=settings.resolved_letterhead_path,
        fonts_dir=settings.resolved_fonts_dir,
        to_name=quotation.to_name,
        from_name=quotation.from_name,
        sections=quotation.sections or [],
        total_label=quotation.total_label,
        total_amount=float(quotation.total_amount),
        note=quotation.note,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
