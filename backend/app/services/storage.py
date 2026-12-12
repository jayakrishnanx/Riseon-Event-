from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
import threading
import time as time_mod
from typing import Any, Callable, Protocol, runtime_checkable
import uuid
from fastapi import Depends
from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload

from app.config import Settings, get_settings
from app.database import get_db
from app.models import (
    Agreement,
    BackupConfig,
    Booking,
    BookingStatus,
    Owner,
    Payment,
    Quotation,
)
from app.services.firestore_client import FirestoreRestClient


def _parse_date(val: Any) -> date:
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    return date.fromisoformat(str(val)[:10])


def _parse_time(val: Any) -> time:
    if isinstance(val, time):
        return val
    return time.fromisoformat(str(val))


def _parse_datetime(val: Any) -> datetime:
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
    if not val:
        return datetime.now(timezone.utc)
    raw = str(val).replace("Z", "+00:00")
    parsed = datetime.fromisoformat(raw)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _parse_optional_datetime(val: Any) -> datetime | None:
    if val is None or val == "":
        return None
    return _parse_datetime(val)


def _is_converted_quotation_expired(
    converted_at: Any, now: datetime | None = None
) -> bool:
    parsed = _parse_optional_datetime(converted_at)
    if parsed is None:
        return False
    ref = now or datetime.now(timezone.utc)
    return (ref - parsed) >= timedelta(days=1)


@dataclass
class OwnerRecord:
    id: int
    username: str
    password_hash: str
    created_at: datetime


@dataclass
class PaymentRecord:
    id: int
    booking_id: int
    amount: float
    method: str
    paid_on: date
    note: str | None


@dataclass
class BookingRecord:
    id: int
    booking_no: str
    customer_name: str
    phone: str
    event_date: date
    start_time: time
    end_time: time
    location: str
    services: str
    total_amount: float
    status: str
    light_sound_team_name: str | None
    dj_artist_name: str | None
    workers_names: str | None
    notes: str | None
    created_at: datetime
    payments: list[PaymentRecord] = field(default_factory=list)


@dataclass
class AgreementRecord:
    id: int
    booking_id: int
    version: int
    form_data: dict
    pdf_path: str
    created_at: datetime


@dataclass
class QuotationRecord:
    id: int
    quotation_no: str
    booking_id: int | None
    to_name: str
    phone: str | None
    venue: str | None
    from_name: str
    sections: list
    total_label: str
    total_amount: float
    note: str | None
    pdf_path: str
    created_at: datetime
    converted_at: datetime | None = None


@dataclass
class BackupConfigRecord:
    id: int
    google_client_id: str | None
    google_client_secret: str | None
    google_refresh_token: str | None
    google_email: str | None
    drive_folder_id: str | None
    drive_folder_name: str | None
    auto_backup_enabled: bool
    backup_interval_hours: int
    last_backup_at: datetime | None
    last_backup_status: str | None
    last_backup_file: str | None
    last_backup_error: str | None


def _find_advance_payment(payments: list[Any]) -> Any | None:
    if not payments:
        return None
    ordered = sorted(payments, key=lambda p: p.id)
    for p in ordered:
        if (p.note or "").strip().lower() == "advance payment":
            return p
    return ordered[0] if len(ordered) == 1 else None


@runtime_checkable
class StorageBackend(Protocol):
    """Unified persistence contract implemented by SQLAlchemy and Firebase Firestore."""

    def ensure_owner(self, username: str, password_hash_fn: Callable[[], str]) -> Any: ...
    def get_owner_by_username(self, username: str) -> Any | None: ...
    def update_owner(
        self, owner_id: int, *, username: str | None = None, password_hash: str | None = None
    ) -> Any: ...

    def list_bookings(
        self,
        q: str | None = None,
        event_date: date | None = None,
        status: BookingStatus | None = None,
    ) -> list[Any]: ...
    def list_all_bookings(self) -> list[Any]: ...
    def list_bookings_in_date_range(self, start_date: date, end_date: date) -> list[Any]: ...
    def find_conflicting_bookings(
        self,
        event_date: date,
        start_time: time,
        end_time: time,
        exclude_id: int | None = None,
    ) -> list[Any]: ...
    def booking_exists(self, booking_id: int) -> bool: ...
    def get_booking(self, booking_id: int) -> Any | None: ...
    def booking_exists(self, booking_id: int) -> bool:
        return self.db.query(Booking.id).filter(Booking.id == booking_id).first() is not None

    def get_booking_with_agreements(
        self, booking_id: int
    ) -> tuple[Any | None, list[AgreementRecord]]: ...
    def create_booking(
        self,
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
    ) -> Any: ...
    def update_booking(
        self,
        booking_id: int,
        updates: dict[str, Any],
        *,
        settle_balance: bool = False,
        advance_amount: float | None = None,
        advance_method: str | None = None,
    ) -> Any | None: ...
    def delete_booking(self, booking_id: int) -> bool: ...

    def add_payment(
        self,
        booking_id: int,
        *,
        amount: float,
        method: str,
        paid_on: date,
        note: str | None,
    ) -> Any: ...
    def delete_payment(self, payment_id: int) -> bool: ...

    def list_agreements(self, booking_id: int) -> list[Any]: ...
    def get_agreement(self, agreement_id: int) -> Any | None: ...
    def create_agreement(
        self, booking_id: int, *, form_data: dict, pdf_path: str
    ) -> Any: ...

    def list_quotations(self, q: str | None = None) -> list[Any]: ...
    def get_quotation(self, quotation_id: int) -> Any | None: ...
    def create_quotation(
        self,
        *,
        booking_id: int | None,
        to_name: str,
        phone: str | None = None,
        venue: str | None = None,
        from_name: str,
        sections: list,
        total_label: str,
        total_amount: float,
        note: str | None,
        pdf_path: str,
        resolve_pdf_path: Callable[[str], str],
    ) -> Any: ...
    def update_quotation(self, quotation_id: int, updates: dict[str, Any]) -> Any | None: ...
    def delete_quotation(self, quotation_id: int) -> Any | None: ...
    def purge_expired_converted_quotations(self) -> int: ...

    def get_or_create_backup_config(self, settings: Settings) -> Any: ...
    def update_backup_config(self, settings: Settings, fields: dict[str, Any]) -> Any: ...
    def export_snapshot_dict(self) -> dict[str, Any]: ...


def _snapshot_from_records(
    bookings: list[Any],
    payments: list[Any],
    agreements: list[Any],
    quotations: list[Any],
    cfg: Any | None,
) -> dict[str, Any]:
    return {
        "app": "Riseon Event Planners",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "bookings": [
            {
                "id": b.id,
                "booking_no": b.booking_no,
                "customer_name": b.customer_name,
                "phone": b.phone,
                "event_date": b.event_date.isoformat(),
                "start_time": b.start_time.isoformat(),
                "end_time": b.end_time.isoformat(),
                "location": b.location,
                "services": b.services,
                "total_amount": float(b.total_amount),
                "status": b.status,
                "light_sound_team_name": b.light_sound_team_name,
                "dj_artist_name": b.dj_artist_name,
                "workers_names": b.workers_names,
                "notes": b.notes,
                "created_at": b.created_at.isoformat() if b.created_at else None,
            }
            for b in bookings
        ],
        "payments": [
            {
                "id": p.id,
                "booking_id": p.booking_id,
                "amount": float(p.amount),
                "method": p.method,
                "paid_on": p.paid_on.isoformat(),
                "note": p.note,
            }
            for p in payments
        ],
        "agreements": [
            {
                "id": a.id,
                "booking_id": a.booking_id,
                "version": a.version,
                "form_data": a.form_data,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in agreements
        ],
        "quotations": [
            {
                "id": q.id,
                "quotation_no": q.quotation_no,
                "booking_id": q.booking_id,
                "to_name": q.to_name,
                "phone": getattr(q, "phone", None),
                "venue": getattr(q, "venue", None),
                "from_name": q.from_name,
                "sections": q.sections,
                "total_label": q.total_label,
                "total_amount": float(q.total_amount),
                "note": q.note,
                "converted_at": (
                    q.converted_at.isoformat() if getattr(q, "converted_at", None) else None
                ),
                "created_at": q.created_at.isoformat() if q.created_at else None,
            }
            for q in quotations
        ],
        "backup_settings": (
            {
                "google_email": cfg.google_email,
                "drive_folder_id": cfg.drive_folder_id,
                "drive_folder_name": cfg.drive_folder_name,
                "auto_backup_enabled": cfg.auto_backup_enabled,
                "backup_interval_hours": cfg.backup_interval_hours,
            }
            if cfg
            else None
        ),
    }


class SqlStore:
    """SQLAlchemy-backed storage for SQLite and PostgreSQL."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def ensure_owner(self, username: str, password_hash_fn: Callable[[], str]) -> Owner:
        owner = self.db.query(Owner).first()
        if owner is None:
            owner = Owner(username=username, password_hash=password_hash_fn())
            self.db.add(owner)
            self.db.commit()
            self.db.refresh(owner)
        return owner

    def get_owner_by_username(self, username: str) -> Owner | None:
        return self.db.query(Owner).filter(Owner.username == username).first()

    def update_owner(
        self, owner_id: int, *, username: str | None = None, password_hash: str | None = None
    ) -> Owner:
        owner = self.db.query(Owner).filter(Owner.id == owner_id).one()
        if username is not None:
            owner.username = username
        if password_hash is not None:
            owner.password_hash = password_hash
        self.db.commit()
        self.db.refresh(owner)
        return owner

    def list_bookings(
        self,
        q: str | None = None,
        event_date: date | None = None,
        status: BookingStatus | None = None,
    ) -> list[Booking]:
        from app.services.bookings import list_bookings_filtered

        return list_bookings_filtered(self.db, q=q, event_date=event_date, status=status)

    def list_all_bookings(self) -> list[Booking]:
        return self.db.query(Booking).options(selectinload(Booking.payments)).all()

    def list_bookings_in_date_range(
        self, start_date: date, end_date: date
    ) -> list[Booking]:
        return (
            self.db.query(Booking)
            .options(selectinload(Booking.payments))
            .filter(Booking.event_date >= start_date, Booking.event_date <= end_date)
            .order_by(Booking.event_date.asc(), Booking.start_time.asc(), Booking.id.asc())
            .all()
        )

    def find_conflicting_bookings(
        self,
        event_date: date,
        start_time: time,
        end_time: time,
        exclude_id: int | None = None,
    ) -> list[Booking]:
        from app.services.bookings import find_conflicting_bookings

        return find_conflicting_bookings(
            self.db,
            event_date=event_date,
            start_time=start_time,
            end_time=end_time,
            exclude_id=exclude_id,
        )

    def get_booking(self, booking_id: int) -> Booking | None:
        return (
            self.db.query(Booking)
            .options(selectinload(Booking.payments))
            .filter(Booking.id == booking_id)
            .first()
        )

    def booking_exists(self, booking_id: int) -> bool:
        return self.db.query(Booking.id).filter(Booking.id == booking_id).first() is not None

    def get_booking_with_agreements(
        self, booking_id: int
    ) -> tuple[Booking | None, list[Agreement]]:
        booking = self.get_booking(booking_id)
        if booking is None:
            return None, []
        return booking, self.list_agreements(booking_id)

    def create_booking(
        self,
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
        from app.services.bookings import create_booking_with_advance

        return create_booking_with_advance(
            self.db,
            customer_name=customer_name,
            phone=phone,
            event_date=event_date,
            start_time=start_time,
            end_time=end_time,
            location=location,
            services=services,
            total_amount=total_amount,
            status=status,
            light_sound_team_name=light_sound_team_name,
            dj_artist_name=dj_artist_name,
            workers_names=workers_names,
            notes=notes,
            advance_amount=advance_amount,
            advance_method=advance_method,
            advance_paid_on=advance_paid_on,
            advance_note=advance_note,
        )

    def update_booking(
        self,
        booking_id: int,
        updates: dict[str, Any],
        *,
        settle_balance: bool = False,
        advance_amount: float | None = None,
        advance_method: str | None = None,
    ) -> Booking | None:
        booking = self.get_booking(booking_id)
        if booking is None:
            return None
        new_start = updates.get("start_time", booking.start_time)
        new_end = updates.get("end_time", booking.end_time)
        if new_end <= new_start:
            raise ValueError("End time must be after start time")
        for field_name, value in updates.items():
            setattr(booking, field_name, value)

        if advance_amount is not None:
            adv_val = round(float(advance_amount), 2)
            adv_payment = _find_advance_payment(booking.payments)
            other_paid = round(
                sum(
                    float(p.amount)
                    for p in booking.payments
                    if adv_payment is None or p.id != adv_payment.id
                ),
                2,
            )
            if adv_val + other_paid > float(booking.total_amount):
                raise ValueError("Advance amount cannot exceed total amount")
            if adv_payment is not None:
                if adv_val <= 0:
                    self.db.delete(adv_payment)
                else:
                    adv_payment.amount = adv_val
                    if advance_method:
                        adv_payment.method = advance_method
            elif adv_val > 0:
                self.db.add(
                    Payment(
                        booking_id=booking.id,
                        amount=adv_val,
                        method=advance_method or "Cash",
                        paid_on=date.today(),
                        note="Advance payment",
                    )
                )
            self.db.flush()

        if settle_balance and booking.status == BookingStatus.COMPLETED.value:
            self.db.refresh(booking, attribute_names=["payments"])
            paid = round(sum(float(p.amount) for p in booking.payments), 2)
            remaining = round(float(booking.total_amount) - paid, 2)
            if remaining > 0:
                self.db.add(
                    Payment(
                        booking_id=booking.id,
                        amount=remaining,
                        method="Cash",
                        paid_on=date.today(),
                        note="Completed event balance",
                    )
                )
        self.db.commit()
        self.db.expire(booking)
        return self.get_booking(booking_id)

    def delete_booking(self, booking_id: int) -> bool:
        booking = self.get_booking(booking_id)
        if booking is None:
            return False
        self.db.delete(booking)
        self.db.commit()
        return True

    def add_payment(
        self,
        booking_id: int,
        *,
        amount: float,
        method: str,
        paid_on: date,
        note: str | None,
    ) -> Payment:
        payment = Payment(
            booking_id=booking_id,
            amount=round(amount, 2),
            method=method,
            paid_on=paid_on,
            note=note,
        )
        self.db.add(payment)
        self.db.commit()
        self.db.refresh(payment)
        return payment

    def delete_payment(self, payment_id: int) -> bool:
        payment = self.db.query(Payment).filter(Payment.id == payment_id).first()
        if payment is None:
            return False
        self.db.delete(payment)
        self.db.commit()
        return True

    def list_agreements(self, booking_id: int) -> list[Agreement]:
        return (
            self.db.query(Agreement)
            .filter(Agreement.booking_id == booking_id)
            .order_by(Agreement.version.desc())
            .all()
        )

    def get_agreement(self, agreement_id: int) -> Agreement | None:
        return self.db.query(Agreement).filter(Agreement.id == agreement_id).first()

    def create_agreement(
        self, booking_id: int, *, form_data: dict, pdf_path: str
    ) -> Agreement:
        max_version = (
            self.db.query(func.max(Agreement.version))
            .filter(Agreement.booking_id == booking_id)
            .scalar()
        )
        next_version = (max_version or 0) + 1
        agreement = Agreement(
            booking_id=booking_id,
            version=next_version,
            form_data=form_data,
            pdf_path=pdf_path,
        )
        self.db.add(agreement)
        self.db.commit()
        self.db.refresh(agreement)
        return agreement

    def purge_expired_converted_quotations(self) -> int:
        now = datetime.now(timezone.utc)
        rows = (
            self.db.query(Quotation)
            .filter(Quotation.converted_at.isnot(None))
            .all()
        )
        deleted = 0
        for row in rows:
            if _is_converted_quotation_expired(row.converted_at, now):
                if row.pdf_path:
                    Path(row.pdf_path).unlink(missing_ok=True)
                self.db.delete(row)
                deleted += 1
        if deleted:
            self.db.commit()
        return deleted

    def list_quotations(self, q: str | None = None) -> list[Quotation]:
        self.purge_expired_converted_quotations()
        query = self.db.query(Quotation)
        if q and q.strip():
            pattern = f"%{q.strip()}%"
            query = query.filter(
                (Quotation.to_name.ilike(pattern))
                | (Quotation.quotation_no.ilike(pattern))
                | (Quotation.phone.ilike(pattern))
                | (Quotation.venue.ilike(pattern))
            )
        return query.order_by(Quotation.id.desc()).all()

    def get_quotation(self, quotation_id: int) -> Quotation | None:
        quotation = self.db.query(Quotation).filter(Quotation.id == quotation_id).first()
        if quotation is not None and _is_converted_quotation_expired(quotation.converted_at):
            if quotation.pdf_path:
                Path(quotation.pdf_path).unlink(missing_ok=True)
            self.db.delete(quotation)
            self.db.commit()
            return None
        return quotation

    def create_quotation(
        self,
        *,
        booking_id: int | None,
        to_name: str,
        phone: str | None = None,
        venue: str | None = None,
        from_name: str,
        sections: list,
        total_label: str,
        total_amount: float,
        note: str | None,
        pdf_path: str,
        resolve_pdf_path: Callable[[str], str],
    ) -> Quotation:
        quotation = Quotation(
            quotation_no=f"TMP-{uuid.uuid4().hex[:12]}",
            booking_id=booking_id,
            to_name=to_name,
            phone=phone,
            venue=venue,
            from_name=from_name,
            sections=sections,
            total_label=total_label,
            total_amount=round(float(total_amount), 2),
            note=note,
            pdf_path=pdf_path,
        )
        self.db.add(quotation)
        self.db.flush()
        quotation.quotation_no = f"QT-{quotation.id:04d}"
        quotation.pdf_path = resolve_pdf_path(quotation.quotation_no)
        self.db.commit()
        self.db.refresh(quotation)
        return quotation

    def update_quotation(
        self, quotation_id: int, updates: dict[str, Any]
    ) -> Quotation | None:
        quotation = self.get_quotation(quotation_id)
        if quotation is None:
            return None
        for field_name, value in updates.items():
            setattr(quotation, field_name, value)
        self.db.commit()
        self.db.refresh(quotation)
        return quotation

    def delete_quotation(self, quotation_id: int) -> Quotation | None:
        quotation = self.get_quotation(quotation_id)
        if quotation is None:
            return None
        self.db.delete(quotation)
        self.db.commit()
        return quotation

    def get_or_create_backup_config(self, settings: Settings) -> BackupConfig:
        cfg = self.db.query(BackupConfig).first()
        if cfg is None:
            cfg = BackupConfig(
                google_refresh_token=settings.google_refresh_token.strip() or None,
                drive_folder_id=settings.google_drive_folder_id.strip() or None,
                auto_backup_enabled=True,
                backup_interval_hours=max(1, settings.google_backup_interval_hours),
            )
            self.db.add(cfg)
            self.db.commit()
            self.db.refresh(cfg)
        else:
            changed = False
            if not cfg.google_refresh_token and settings.google_refresh_token.strip():
                cfg.google_refresh_token = settings.google_refresh_token.strip()
                changed = True
            if not cfg.drive_folder_id and settings.google_drive_folder_id.strip():
                cfg.drive_folder_id = settings.google_drive_folder_id.strip()
                changed = True
            if changed:
                self.db.commit()
                self.db.refresh(cfg)
        return cfg

    def update_backup_config(
        self, settings: Settings, fields: dict[str, Any]
    ) -> BackupConfig:
        cfg = self.get_or_create_backup_config(settings)
        for field_name, value in fields.items():
            setattr(cfg, field_name, value)
        self.db.commit()
        self.db.refresh(cfg)
        return cfg

    def export_snapshot_dict(self) -> dict[str, Any]:
        bookings = self.db.query(Booking).order_by(Booking.id.asc()).all()
        payments = self.db.query(Payment).order_by(Payment.id.asc()).all()
        agreements = self.db.query(Agreement).order_by(Agreement.id.asc()).all()
        quotations = self.db.query(Quotation).order_by(Quotation.id.asc()).all()
        cfg = self.db.query(BackupConfig).first()
        return _snapshot_from_records(bookings, payments, agreements, quotations, cfg)


_OWNER_CACHE_LOCK = threading.Lock()
_OWNER_CACHE: dict[tuple[str, str], tuple[OwnerRecord, float]] = {}
_OWNER_CACHE_TTL_SECONDS = 1800.0
_BACKUP_CFG_CACHE: dict[str, tuple[BackupConfigRecord, float]] = {}
_BACKUP_CFG_TTL_SECONDS = 300.0


class FirestoreStore:
    """Google Firebase Cloud Firestore storage implementation."""

    def __init__(self, settings: Settings) -> None:
        creds = settings.firebase_credentials
        if creds is None:
            raise RuntimeError("Firebase credentials are not configured.")
        self.client = FirestoreRestClient(
            project_id=creds["project_id"],
            client_email=creds["client_email"],
            private_key=creds["private_key"],
            database_id=settings.firebase_database_id,
        )

    @staticmethod
    def _to_owner(doc: dict[str, Any]) -> OwnerRecord:
        return OwnerRecord(
            id=int(doc["id"]),
            username=doc["username"],
            password_hash=doc["password_hash"],
            created_at=_parse_datetime(doc.get("created_at")),
        )

    @staticmethod
    def _to_payment(doc: dict[str, Any]) -> PaymentRecord:
        return PaymentRecord(
            id=int(doc["id"]),
            booking_id=int(doc["booking_id"]),
            amount=float(doc["amount"]),
            method=doc["method"],
            paid_on=_parse_date(doc["paid_on"]),
            note=doc.get("note"),
        )

    @staticmethod
    def _to_booking(
        doc: dict[str, Any], payments: list[PaymentRecord]
    ) -> BookingRecord:
        return BookingRecord(
            id=int(doc["id"]),
            booking_no=doc["booking_no"],
            customer_name=doc["customer_name"],
            phone=doc["phone"],
            event_date=_parse_date(doc["event_date"]),
            start_time=_parse_time(doc["start_time"]),
            end_time=_parse_time(doc["end_time"]),
            location=doc["location"],
            services=doc["services"],
            total_amount=float(doc["total_amount"]),
            status=doc["status"],
            light_sound_team_name=doc.get("light_sound_team_name"),
            dj_artist_name=doc.get("dj_artist_name"),
            workers_names=doc.get("workers_names"),
            notes=doc.get("notes"),
            created_at=_parse_datetime(doc.get("created_at")),
            payments=payments,
        )

    @staticmethod
    def _to_agreement(doc: dict[str, Any]) -> AgreementRecord:
        return AgreementRecord(
            id=int(doc["id"]),
            booking_id=int(doc["booking_id"]),
            version=int(doc["version"]),
            form_data=doc.get("form_data") or {},
            pdf_path=doc.get("pdf_path", ""),
            created_at=_parse_datetime(doc.get("created_at")),
        )

    @staticmethod
    def _to_quotation(doc: dict[str, Any]) -> QuotationRecord:
        booking_id = doc.get("booking_id")
        return QuotationRecord(
            id=int(doc["id"]),
            quotation_no=doc["quotation_no"],
            booking_id=int(booking_id) if booking_id is not None else None,
            to_name=doc["to_name"],
            phone=doc.get("phone"),
            venue=doc.get("venue"),
            from_name=doc.get("from_name", "Riseon Event Planners"),
            sections=doc.get("sections") or [],
            total_label=doc.get("total_label", "TOTAL COMBO AMOUNT (MRP):"),
            total_amount=float(doc["total_amount"]),
            note=doc.get("note"),
            pdf_path=doc.get("pdf_path", ""),
            created_at=_parse_datetime(doc.get("created_at")),
            converted_at=_parse_optional_datetime(doc.get("converted_at")),
        )

    @staticmethod
    def _to_backup_config(doc: dict[str, Any]) -> BackupConfigRecord:
        return BackupConfigRecord(
            id=int(doc.get("id", 1)),
            google_client_id=doc.get("google_client_id"),
            google_client_secret=doc.get("google_client_secret"),
            google_refresh_token=doc.get("google_refresh_token"),
            google_email=doc.get("google_email"),
            drive_folder_id=doc.get("drive_folder_id"),
            drive_folder_name=doc.get("drive_folder_name"),
            auto_backup_enabled=bool(doc.get("auto_backup_enabled", True)),
            backup_interval_hours=int(doc.get("backup_interval_hours", 24)),
            last_backup_at=_parse_optional_datetime(doc.get("last_backup_at")),
            last_backup_status=doc.get("last_backup_status"),
            last_backup_file=doc.get("last_backup_file"),
            last_backup_error=doc.get("last_backup_error"),
        )

    def _payments_by_booking(self) -> dict[int, list[PaymentRecord]]:
        grouped: dict[int, list[PaymentRecord]] = {}
        for doc in self.client.list_docs("payments"):
            rec = self._to_payment(doc)
            grouped.setdefault(rec.booking_id, []).append(rec)
        for items in grouped.values():
            items.sort(key=lambda p: (p.paid_on, p.id), reverse=True)
        return grouped

    def _cache_owner(self, record: OwnerRecord) -> OwnerRecord:
        expires = time_mod.time() + _OWNER_CACHE_TTL_SECONDS
        with _OWNER_CACHE_LOCK:
            _OWNER_CACHE[(self.client.project_id, record.username)] = (record, expires)
            _OWNER_CACHE[(self.client.project_id, "__first__")] = (record, expires)
        return record

    def _invalidate_owner_cache(self) -> None:
        with _OWNER_CACHE_LOCK:
            keys = [k for k in _OWNER_CACHE if k[0] == self.client.project_id]
            for k in keys:
                _OWNER_CACHE.pop(k, None)

    def ensure_owner(
        self, username: str, password_hash_fn: Callable[[], str]
    ) -> OwnerRecord:
        now_ts = time_mod.time()
        with _OWNER_CACHE_LOCK:
            cached = _OWNER_CACHE.get((self.client.project_id, "__first__"))
            if cached and cached[1] > now_ts:
                return cached[0]

        first_doc = self.client.get_doc("owners", 1)
        if first_doc is not None:
            return self._cache_owner(self._to_owner(first_doc))

        existing = self.client.list_docs("owners")
        if existing:
            existing.sort(key=lambda d: int(d["id"]))
            return self._cache_owner(self._to_owner(existing[0]))
        now = datetime.now(timezone.utc)
        doc = {
            "id": 1,
            "username": username,
            "password_hash": password_hash_fn(),
            "created_at": now.isoformat(),
        }
        self.client.set_doc("owners", 1, doc)
        return self._cache_owner(self._to_owner(doc))

    def get_owner_by_username(self, username: str) -> OwnerRecord | None:
        now_ts = time_mod.time()
        with _OWNER_CACHE_LOCK:
            cached = _OWNER_CACHE.get((self.client.project_id, username))
            if cached and cached[1] > now_ts:
                return cached[0]

        first_doc = self.client.get_doc("owners", 1)
        if first_doc is not None and first_doc.get("username") == username:
            return self._cache_owner(self._to_owner(first_doc))

        for doc in self.client.list_docs("owners"):
            if doc.get("username") == username:
                return self._cache_owner(self._to_owner(doc))
        return None

    def update_owner(
        self, owner_id: int, *, username: str | None = None, password_hash: str | None = None
    ) -> OwnerRecord:
        doc = self.client.get_doc("owners", owner_id)
        if doc is None:
            raise RuntimeError("Owner record not found in Firestore")
        if username is not None:
            doc["username"] = username
        if password_hash is not None:
            doc["password_hash"] = password_hash
        self.client.set_doc("owners", owner_id, doc)
        self._invalidate_owner_cache()
        return self._cache_owner(self._to_owner(doc))

    def list_all_bookings(self) -> list[BookingRecord]:
        with ThreadPoolExecutor(max_workers=2) as pool:
            bookings_fut = pool.submit(self.client.list_docs, "bookings")
            payments_fut = pool.submit(self.client.list_docs, "payments")
            booking_docs = bookings_fut.result()
            payment_docs = payments_fut.result()

        payments_map: dict[int, list[PaymentRecord]] = {}
        for doc in payment_docs:
            rec = self._to_payment(doc)
            payments_map.setdefault(rec.booking_id, []).append(rec)
        for items in payments_map.values():
            items.sort(key=lambda p: (p.paid_on, p.id), reverse=True)

        return [
            self._to_booking(doc, payments_map.get(int(doc["id"]), []))
            for doc in booking_docs
        ]

    def list_bookings(
        self,
        q: str | None = None,
        event_date: date | None = None,
        status: BookingStatus | None = None,
    ) -> list[BookingRecord]:
        results = self.list_all_bookings()
        if q and q.strip():
            needle = q.strip().lower()
            results = [
                b
                for b in results
                if needle in b.customer_name.lower()
                or needle in b.phone.lower()
                or needle in b.booking_no.lower()
                or needle in b.location.lower()
            ]
        if event_date is not None:
            results = [b for b in results if b.event_date == event_date]
        if status is not None:
            results = [b for b in results if b.status == status.value]
        results.sort(key=lambda b: (-b.event_date.toordinal(), b.start_time, -b.id))
        return results

    def list_bookings_in_date_range(
        self, start_date: date, end_date: date
    ) -> list[BookingRecord]:
        results = [
            b
            for b in self.list_all_bookings()
            if start_date <= b.event_date <= end_date
        ]
        results.sort(key=lambda b: (b.event_date, b.start_time, b.id))
        return results

    def find_conflicting_bookings(
        self,
        event_date: date,
        start_time: time,
        end_time: time,
        exclude_id: int | None = None,
    ) -> list[BookingRecord]:
        results = [
            b
            for b in self.list_all_bookings()
            if b.event_date == event_date
            and b.status != BookingStatus.CANCELLED.value
            and b.start_time < end_time
            and b.end_time > start_time
            and (exclude_id is None or b.id != exclude_id)
        ]
        results.sort(key=lambda b: (b.start_time, b.id))
        return results

    def booking_exists(self, booking_id: int) -> bool:
        return self.client.get_doc("bookings", booking_id) is not None

    def get_booking(self, booking_id: int) -> BookingRecord | None:
        with ThreadPoolExecutor(max_workers=2) as pool:
            doc_fut = pool.submit(self.client.get_doc, "bookings", booking_id)
            pay_fut = pool.submit(self.client.list_docs, "payments")
            doc = doc_fut.result()
            if doc is None:
                return None
            pay_docs = pay_fut.result()
        payments = [
            self._to_payment(p)
            for p in pay_docs
            if int(p["booking_id"]) == booking_id
        ]
        payments.sort(key=lambda p: (p.paid_on, p.id), reverse=True)
        return self._to_booking(doc, payments)

    def booking_exists(self, booking_id: int) -> bool:
        return self.db.query(Booking.id).filter(Booking.id == booking_id).first() is not None

    def get_booking_with_agreements(
        self, booking_id: int
    ) -> tuple[BookingRecord | None, list[AgreementRecord]]:
        with ThreadPoolExecutor(max_workers=3) as pool:
            doc_fut = pool.submit(self.client.get_doc, "bookings", booking_id)
            pay_fut = pool.submit(self.client.list_docs, "payments")
            agr_fut = pool.submit(self.client.list_docs, "agreements")
            doc = doc_fut.result()
            if doc is None:
                return None, []
            pay_docs = pay_fut.result()
            agr_docs = agr_fut.result()
        payments = [
            self._to_payment(p)
            for p in pay_docs
            if int(p["booking_id"]) == booking_id
        ]
        payments.sort(key=lambda p: (p.paid_on, p.id), reverse=True)
        agreements = [
            self._to_agreement(a)
            for a in agr_docs
            if int(a["booking_id"]) == booking_id
        ]
        agreements.sort(key=lambda a: a.version, reverse=True)
        return self._to_booking(doc, payments), agreements

    def create_booking(
        self,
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
    ) -> BookingRecord:
        has_advance = advance_amount > 0
        if has_advance:
            booking_id, payment_id = self.client.next_sequences_batch(
                ["bookings", "payments"]
            )
        else:
            booking_id = self.client.next_sequence("bookings")
            payment_id = None

        now = datetime.now(timezone.utc)
        doc = {
            "id": booking_id,
            "booking_no": f"BK-{booking_id:04d}",
            "customer_name": customer_name,
            "phone": phone,
            "event_date": event_date.isoformat(),
            "start_time": start_time.isoformat(),
            "end_time": end_time.isoformat(),
            "location": location,
            "services": services,
            "total_amount": round(total_amount, 2),
            "status": status.value,
            "light_sound_team_name": light_sound_team_name,
            "dj_artist_name": dj_artist_name,
            "workers_names": workers_names,
            "notes": notes,
            "created_at": now.isoformat(),
        }

        payments: list[PaymentRecord] = []
        if has_advance and payment_id is not None:
            payment_doc = {
                "id": payment_id,
                "booking_id": booking_id,
                "amount": round(advance_amount, 2),
                "method": advance_method,
                "paid_on": (advance_paid_on or date.today()).isoformat(),
                "note": (advance_note or "Advance payment").strip(),
            }
            with ThreadPoolExecutor(max_workers=2) as pool:
                b_fut = pool.submit(self.client.set_doc, "bookings", booking_id, doc)
                p_fut = pool.submit(self.client.set_doc, "payments", payment_id, payment_doc)
                b_fut.result()
                p_fut.result()
            payments.append(self._to_payment(payment_doc))
        else:
            self.client.set_doc("bookings", booking_id, doc)

        return self._to_booking(doc, payments)

    def update_booking(
        self,
        booking_id: int,
        updates: dict[str, Any],
        *,
        settle_balance: bool = False,
        advance_amount: float | None = None,
        advance_method: str | None = None,
    ) -> BookingRecord | None:
        with ThreadPoolExecutor(max_workers=2) as pool:
            doc_fut = pool.submit(self.client.get_doc, "bookings", booking_id)
            pay_fut = pool.submit(self.client.list_docs, "payments")
            doc = doc_fut.result()
            if doc is None:
                return None
            pay_docs = pay_fut.result()

        current = self._to_booking(doc, [])
        new_start = updates.get("start_time", current.start_time)
        new_end = updates.get("end_time", current.end_time)
        if new_end <= new_start:
            raise ValueError("End time must be after start time")

        for key, value in updates.items():
            if isinstance(value, (date, time, datetime)):
                doc[key] = value.isoformat()
            else:
                doc[key] = value

        payments = [
            self._to_payment(p)
            for p in pay_docs
            if int(p["booking_id"]) == booking_id
        ]

        adv_payment_id_to_delete: int | None = None
        adv_payment_doc_to_set: dict[str, Any] | None = None
        new_adv_doc_amount: float | None = None

        if advance_amount is not None:
            adv_val = round(float(advance_amount), 2)
            adv_payment = _find_advance_payment(payments)
            other_paid = round(
                sum(
                    float(p.amount)
                    for p in payments
                    if adv_payment is None or p.id != adv_payment.id
                ),
                2,
            )
            if adv_val + other_paid > float(doc["total_amount"]):
                raise ValueError("Advance amount cannot exceed total amount")
            if adv_payment is not None:
                if adv_val <= 0:
                    adv_payment_id_to_delete = adv_payment.id
                    payments = [p for p in payments if p.id != adv_payment.id]
                else:
                    adv_payment_doc_to_set = {
                        "id": adv_payment.id,
                        "booking_id": booking_id,
                        "amount": adv_val,
                        "method": advance_method or adv_payment.method,
                        "paid_on": adv_payment.paid_on.isoformat(),
                        "note": adv_payment.note or "Advance payment",
                    }
                    payments = [
                        self._to_payment(adv_payment_doc_to_set)
                        if p.id == adv_payment.id
                        else p
                        for p in payments
                    ]
            elif adv_val > 0:
                new_adv_doc_amount = adv_val

        remaining = 0.0
        if settle_balance and doc.get("status") == BookingStatus.COMPLETED.value:
            paid = round(
                sum(float(p.amount) for p in payments) + (new_adv_doc_amount or 0.0),
                2,
            )
            remaining = round(float(doc["total_amount"]) - paid, 2)

        seq_requests = []
        if new_adv_doc_amount is not None:
            seq_requests.append("payments")
        if remaining > 0:
            seq_requests.append("payments")

        with ThreadPoolExecutor(max_workers=4) as pool:
            write_futs = [pool.submit(self.client.set_doc, "bookings", booking_id, doc)]
            if adv_payment_id_to_delete is not None:
                write_futs.append(
                    pool.submit(
                        self.client.delete_doc, "payments", adv_payment_id_to_delete
                    )
                )
            if adv_payment_doc_to_set is not None:
                write_futs.append(
                    pool.submit(
                        self.client.set_doc,
                        "payments",
                        adv_payment_doc_to_set["id"],
                        adv_payment_doc_to_set,
                    )
                )
            seq_fut = (
                pool.submit(self.client.next_sequences_batch, seq_requests)
                if seq_requests
                else None
            )
            for f in write_futs:
                f.result()
            new_ids = seq_fut.result() if seq_fut is not None else []

        follow_ups: list[dict[str, Any]] = []
        id_idx = 0
        if new_adv_doc_amount is not None:
            adv_id = new_ids[id_idx]
            id_idx += 1
            follow_ups.append(
                {
                    "id": adv_id,
                    "booking_id": booking_id,
                    "amount": new_adv_doc_amount,
                    "method": advance_method or "Cash",
                    "paid_on": date.today().isoformat(),
                    "note": "Advance payment",
                }
            )
        if remaining > 0:
            rem_id = new_ids[id_idx]
            follow_ups.append(
                {
                    "id": rem_id,
                    "booking_id": booking_id,
                    "amount": remaining,
                    "method": "Cash",
                    "paid_on": date.today().isoformat(),
                    "note": "Completed event balance",
                }
            )
        if follow_ups:
            with ThreadPoolExecutor(max_workers=len(follow_ups)) as pool:
                futs = [
                    pool.submit(self.client.set_doc, "payments", pdoc["id"], pdoc)
                    for pdoc in follow_ups
                ]
                for f in futs:
                    f.result()
            for pdoc in follow_ups:
                payments.append(self._to_payment(pdoc))

        payments.sort(key=lambda p: (p.paid_on, p.id), reverse=True)
        return self._to_booking(doc, payments)

    def delete_booking(self, booking_id: int) -> bool:
        with ThreadPoolExecutor(max_workers=4) as pool:
            doc_fut = pool.submit(self.client.get_doc, "bookings", booking_id)
            pay_fut = pool.submit(self.client.list_docs, "payments")
            agr_fut = pool.submit(self.client.list_docs, "agreements")
            quo_fut = pool.submit(self.client.list_docs, "quotations")
            doc = doc_fut.result()
            if doc is None:
                return False
            pay_docs = pay_fut.result()
            agr_docs = agr_fut.result()
            quo_docs = quo_fut.result()

        tasks: list[tuple[Callable[..., Any], tuple[Any, ...]]] = [
            (self.client.delete_doc, ("bookings", booking_id))
        ]
        for p in pay_docs:
            if int(p["booking_id"]) == booking_id:
                tasks.append((self.client.delete_doc, ("payments", p["id"])))
        for a in agr_docs:
            if int(a["booking_id"]) == booking_id:
                tasks.append((self.client.delete_doc, ("agreements", a["id"])))
        for q in quo_docs:
            if q.get("booking_id") == booking_id:
                q["booking_id"] = None
                tasks.append((self.client.set_doc, ("quotations", q["id"], q)))

        with ThreadPoolExecutor(max_workers=min(8, len(tasks))) as pool:
            futs = [pool.submit(fn, *args) for fn, args in tasks]
            for fut in futs:
                fut.result()
        return True

    def add_payment(
        self,
        booking_id: int,
        *,
        amount: float,
        method: str,
        paid_on: date,
        note: str | None,
    ) -> PaymentRecord:
        payment_id = self.client.next_sequence("payments")
        doc = {
            "id": payment_id,
            "booking_id": booking_id,
            "amount": round(amount, 2),
            "method": method,
            "paid_on": paid_on.isoformat(),
            "note": note,
        }
        self.client.set_doc("payments", payment_id, doc)
        return self._to_payment(doc)

    def delete_payment(self, payment_id: int) -> bool:
        doc = self.client.get_doc("payments", payment_id)
        if doc is None:
            return False
        self.client.delete_doc("payments", payment_id)
        return True

    def list_agreements(self, booking_id: int) -> list[AgreementRecord]:
        items = [
            self._to_agreement(d)
            for d in self.client.list_docs("agreements")
            if int(d["booking_id"]) == booking_id
        ]
        items.sort(key=lambda a: a.version, reverse=True)
        return items

    def get_agreement(self, agreement_id: int) -> AgreementRecord | None:
        doc = self.client.get_doc("agreements", agreement_id)
        return self._to_agreement(doc) if doc is not None else None

    def create_agreement(
        self, booking_id: int, *, form_data: dict, pdf_path: str
    ) -> AgreementRecord:
        existing = self.list_agreements(booking_id)
        next_version = max((a.version for a in existing), default=0) + 1
        agreement_id = self.client.next_sequence("agreements")
        now = datetime.now(timezone.utc)
        doc = {
            "id": agreement_id,
            "booking_id": booking_id,
            "version": next_version,
            "form_data": form_data,
            "pdf_path": pdf_path,
            "created_at": now.isoformat(),
        }
        self.client.set_doc("agreements", agreement_id, doc)
        return self._to_agreement(doc)

    def purge_expired_converted_quotations(self) -> int:
        now = datetime.now(timezone.utc)
        deleted = 0
        for doc in self.client.list_docs("quotations"):
            if _is_converted_quotation_expired(doc.get("converted_at"), now):
                if doc.get("pdf_path"):
                    Path(doc["pdf_path"]).unlink(missing_ok=True)
                self.client.delete_doc("quotations", int(doc["id"]))
                deleted += 1
        return deleted

    def list_quotations(self, q: str | None = None) -> list[QuotationRecord]:
        now = datetime.now(timezone.utc)
        items: list[QuotationRecord] = []
        for d in self.client.list_docs("quotations"):
            if _is_converted_quotation_expired(d.get("converted_at"), now):
                if d.get("pdf_path"):
                    Path(d["pdf_path"]).unlink(missing_ok=True)
                self.client.delete_doc("quotations", int(d["id"]))
                continue
            items.append(self._to_quotation(d))
        if q and q.strip():
            needle = q.strip().lower()
            items = [
                item
                for item in items
                if needle in item.to_name.lower()
                or needle in item.quotation_no.lower()
                or needle in (item.phone or "").lower()
                or needle in (item.venue or "").lower()
            ]
        items.sort(key=lambda item: item.id, reverse=True)
        return items

    def get_quotation(self, quotation_id: int) -> QuotationRecord | None:
        doc = self.client.get_doc("quotations", quotation_id)
        if doc is None:
            return None
        if _is_converted_quotation_expired(doc.get("converted_at")):
            if doc.get("pdf_path"):
                Path(doc["pdf_path"]).unlink(missing_ok=True)
            self.client.delete_doc("quotations", quotation_id)
            return None
        return self._to_quotation(doc)

    def create_quotation(
        self,
        *,
        booking_id: int | None,
        to_name: str,
        phone: str | None = None,
        venue: str | None = None,
        from_name: str,
        sections: list,
        total_label: str,
        total_amount: float,
        note: str | None,
        pdf_path: str,
        resolve_pdf_path: Callable[[str], str],
    ) -> QuotationRecord:
        quotation_id = self.client.next_sequence("quotations")
        quotation_no = f"QT-{quotation_id:04d}"
        now = datetime.now(timezone.utc)
        doc = {
            "id": quotation_id,
            "quotation_no": quotation_no,
            "booking_id": booking_id,
            "to_name": to_name,
            "phone": phone,
            "venue": venue,
            "from_name": from_name,
            "sections": sections,
            "total_label": total_label,
            "total_amount": round(float(total_amount), 2),
            "note": note,
            "pdf_path": resolve_pdf_path(quotation_no),
            "converted_at": None,
            "created_at": now.isoformat(),
        }
        self.client.set_doc("quotations", quotation_id, doc)
        return self._to_quotation(doc)

    def update_quotation(
        self, quotation_id: int, updates: dict[str, Any]
    ) -> QuotationRecord | None:
        doc = self.client.get_doc("quotations", quotation_id)
        if doc is None:
            return None
        for key, value in updates.items():
            doc[key] = value.isoformat() if isinstance(value, datetime) else value
        self.client.set_doc("quotations", quotation_id, doc)
        return self._to_quotation(doc)

    def delete_quotation(self, quotation_id: int) -> QuotationRecord | None:
        doc = self.client.get_doc("quotations", quotation_id)
        if doc is None:
            return None
        self.client.delete_doc("quotations", quotation_id)
        return self._to_quotation(doc)

    def get_or_create_backup_config(self, settings: Settings) -> BackupConfigRecord:
        now_ts = time_mod.time()
        with _OWNER_CACHE_LOCK:
            cached = _BACKUP_CFG_CACHE.get(self.client.project_id)
            if cached and cached[1] > now_ts:
                return cached[0]

        doc = self.client.get_doc("backup_configs", 1)
        if doc is None:
            doc = {
                "id": 1,
                "google_client_id": None,
                "google_client_secret": None,
                "google_refresh_token": settings.google_refresh_token.strip() or None,
                "google_email": None,
                "drive_folder_id": settings.google_drive_folder_id.strip() or None,
                "drive_folder_name": None,
                "auto_backup_enabled": True,
                "backup_interval_hours": max(1, settings.google_backup_interval_hours),
                "last_backup_at": None,
                "last_backup_status": None,
                "last_backup_file": None,
                "last_backup_error": None,
            }
            self.client.set_doc("backup_configs", 1, doc)
        else:
            changed = False
            if not doc.get("google_refresh_token") and settings.google_refresh_token.strip():
                doc["google_refresh_token"] = settings.google_refresh_token.strip()
                changed = True
            if not doc.get("drive_folder_id") and settings.google_drive_folder_id.strip():
                doc["drive_folder_id"] = settings.google_drive_folder_id.strip()
                changed = True
            if changed:
                self.client.set_doc("backup_configs", 1, doc)
        record = self._to_backup_config(doc)
        with _OWNER_CACHE_LOCK:
            _BACKUP_CFG_CACHE[self.client.project_id] = (
                record,
                time_mod.time() + _BACKUP_CFG_TTL_SECONDS,
            )
        return record

    def update_backup_config(
        self, settings: Settings, fields: dict[str, Any]
    ) -> BackupConfigRecord:
        doc = self.client.get_doc("backup_configs", 1)
        if doc is None:
            self.get_or_create_backup_config(settings)
            doc = self.client.get_doc("backup_configs", 1) or {"id": 1}
        for key, value in fields.items():
            if isinstance(value, datetime):
                doc[key] = value.isoformat()
            else:
                doc[key] = value
        self.client.set_doc("backup_configs", 1, doc)
        record = self._to_backup_config(doc)
        with _OWNER_CACHE_LOCK:
            _BACKUP_CFG_CACHE[self.client.project_id] = (
                record,
                time_mod.time() + _BACKUP_CFG_TTL_SECONDS,
            )
        return record

    def export_snapshot_dict(self) -> dict[str, Any]:
        with ThreadPoolExecutor(max_workers=5) as pool:
            b_fut = pool.submit(self.client.list_docs, "bookings")
            p_fut = pool.submit(self.client.list_docs, "payments")
            a_fut = pool.submit(self.client.list_docs, "agreements")
            q_fut = pool.submit(self.client.list_docs, "quotations")
            c_fut = pool.submit(self.client.get_doc, "backup_configs", 1)

            bookings = sorted(
                [self._to_booking(d, []) for d in b_fut.result()],
                key=lambda b: b.id,
            )
            payments = sorted(
                [self._to_payment(d) for d in p_fut.result()],
                key=lambda p: p.id,
            )
            agreements = sorted(
                [self._to_agreement(d) for d in a_fut.result()],
                key=lambda a: a.id,
            )
            quotations = sorted(
                [self._to_quotation(d) for d in q_fut.result()],
                key=lambda q: q.id,
            )
            cfg_doc = c_fut.result()
        cfg = self._to_backup_config(cfg_doc) if cfg_doc else None
        return _snapshot_from_records(bookings, payments, agreements, quotations, cfg)


def as_store(db_or_store: Session | StorageBackend) -> StorageBackend:
    if isinstance(db_or_store, StorageBackend):
        return db_or_store
    return SqlStore(db_or_store)


def get_store(
    settings: Settings = Depends(get_settings),
    db: Session | None = Depends(get_db),
) -> StorageBackend:
    if settings.firebase_enabled:
        return FirestoreStore(settings)
    if db is None:
        raise RuntimeError("SQL database session is unavailable.")
    return SqlStore(db)
