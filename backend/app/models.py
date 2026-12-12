from datetime import date, datetime, time, timezone
from enum import Enum
from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, JSON, String, Text, Time
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class BookingStatus(str, Enum):
    CONFIRMED = "Confirmed"
    COMPLETED = "Completed"
    CANCELLED = "Cancelled"


class PaymentMethod(str, Enum):
    CASH = "Cash"
    UPI = "UPI"
    BANK = "Bank"


class Owner(Base):
    """Single business owner account."""

    __tablename__ = "owners"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    username: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class Booking(Base):
    """Customer event booking."""

    __tablename__ = "bookings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    booking_no: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    customer_name: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    phone: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    event_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    location: Mapped[str] = mapped_column(String(255), nullable=False)
    services: Mapped[str] = mapped_column(Text, nullable=False)
    total_amount: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default=BookingStatus.CONFIRMED.value, nullable=False, index=True
    )
    light_sound_team_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    dj_artist_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    workers_names: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    payments: Mapped[list["Payment"]] = relationship(
        "Payment",
        back_populates="booking",
        cascade="all, delete-orphan",
        order_by="Payment.paid_on.desc(), Payment.id.desc()",
    )
    agreements: Mapped[list["Agreement"]] = relationship(
        "Agreement",
        back_populates="booking",
        cascade="all, delete-orphan",
        order_by="Agreement.version.desc()",
    )


class Payment(Base):
    """Payment made toward a booking."""

    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    booking_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    method: Mapped[str] = mapped_column(String(20), nullable=False)
    paid_on: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    booking: Mapped[Booking] = relationship("Booking", back_populates="payments")


class Agreement(Base):
    """Generated versioned agreement PDF for a booking."""

    __tablename__ = "agreements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    booking_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    form_data: Mapped[dict] = mapped_column(JSON, nullable=False)
    pdf_path: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    booking: Mapped[Booking] = relationship("Booking", back_populates="agreements")


class BackupConfig(Base):
    """Stores Google Drive automatic backup connection and status."""

    __tablename__ = "backup_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    google_client_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    google_client_secret: Mapped[str | None] = mapped_column(Text, nullable=True)
    google_refresh_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    google_email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    drive_folder_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    drive_folder_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    auto_backup_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    backup_interval_hours: Mapped[int] = mapped_column(Integer, default=24, nullable=False)
    last_backup_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_backup_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    last_backup_file: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_backup_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class Quotation(Base):
    """Generated event quotation PDF (standalone or linked to a booking)."""

    __tablename__ = "quotations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    quotation_no: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    booking_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("bookings.id", ondelete="SET NULL"), nullable=True, index=True
    )
    to_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    venue: Mapped[str | None] = mapped_column(String(255), nullable=True)
    from_name: Mapped[str] = mapped_column(String(200), default="Riseon Event Planners", nullable=False)
    sections: Mapped[list] = mapped_column(JSON, nullable=False)
    total_label: Mapped[str] = mapped_column(
        String(150), default="TOTAL COMBO AMOUNT (MRP):", nullable=False
    )
    total_amount: Mapped[float] = mapped_column(Float, nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    pdf_path: Mapped[str] = mapped_column(String(500), nullable=False)
    converted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
