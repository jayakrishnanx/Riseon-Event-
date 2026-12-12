from datetime import date, datetime, time
import re
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models import BookingStatus, PaymentMethod


PHONE_RE = re.compile(r"^[+\d][\d\s\-()]{6,24}$")


def validate_phone_number(value: str) -> str:
    cleaned = value.strip()
    digits = re.sub(r"\D", "", cleaned)
    if not PHONE_RE.match(cleaned) or len(digits) < 7 or len(digits) > 15:
        raise ValueError("Enter a valid phone number (7 to 15 digits)")
    return cleaned


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=200)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    username: str
    dashboard: "DashboardResponse | None" = None


class OwnerResponse(BaseModel):
    id: int
    username: str


class UpdateCredentialsRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=200)
    new_username: str | None = Field(default=None, min_length=1, max_length=100)
    new_password: str | None = Field(default=None, min_length=4, max_length=200)

    @field_validator("new_username")
    @classmethod
    def clean_username(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Username cannot be empty")
        return stripped


class PaymentCreate(BaseModel):
    amount: float = Field(..., gt=0)
    method: PaymentMethod = PaymentMethod.CASH
    paid_on: date = Field(default_factory=date.today)
    note: str | None = Field(default=None, max_length=500)

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    booking_id: int
    amount: float
    method: PaymentMethod
    paid_on: date
    note: str | None


class BookingBase(BaseModel):
    customer_name: str = Field(..., min_length=1, max_length=150)
    phone: str = Field(..., min_length=7, max_length=30)
    event_date: date
    start_time: time
    end_time: time
    location: str = Field(..., min_length=1, max_length=255)
    services: str = Field(..., min_length=1, max_length=2000)
    total_amount: float = Field(..., gt=0)
    status: BookingStatus = BookingStatus.CONFIRMED
    light_sound_team_name: str | None = Field(default=None, max_length=150)
    dj_artist_name: str | None = Field(default=None, max_length=150)
    workers_names: str | None = Field(default=None, max_length=1000)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("customer_name", "location", "services")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("This field cannot be empty")
        return stripped

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        return validate_phone_number(value)

    @field_validator("light_sound_team_name", "dj_artist_name", "workers_names", "notes")
    @classmethod
    def clean_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def validate_time_range(self):
        if self.end_time <= self.start_time:
            raise ValueError("End time must be after start time")
        return self


class BookingCreate(BookingBase):
    advance_amount: float = Field(default=0, ge=0)
    advance_method: PaymentMethod = PaymentMethod.CASH
    advance_paid_on: date | None = None
    advance_note: str | None = Field(default="Advance payment", max_length=500)
    quotation_id: int | None = None

    @model_validator(mode="after")
    def validate_advance(self):
        if self.advance_amount > self.total_amount:
            raise ValueError("Advance amount cannot exceed total amount")
        return self


class BookingUpdate(BaseModel):
    customer_name: str | None = Field(default=None, min_length=1, max_length=150)
    phone: str | None = Field(default=None, min_length=7, max_length=30)
    event_date: date | None = None
    start_time: time | None = None
    end_time: time | None = None
    location: str | None = Field(default=None, min_length=1, max_length=255)
    services: str | None = Field(default=None, min_length=1, max_length=2000)
    total_amount: float | None = Field(default=None, gt=0)
    status: BookingStatus | None = None
    light_sound_team_name: str | None = Field(default=None, max_length=150)
    dj_artist_name: str | None = Field(default=None, max_length=150)
    workers_names: str | None = Field(default=None, max_length=1000)
    notes: str | None = Field(default=None, max_length=2000)
    settle_balance: bool = False
    advance_amount: float | None = Field(default=None, ge=0)
    advance_method: PaymentMethod | None = None

    @field_validator("customer_name", "location", "services")
    @classmethod
    def strip_if_provided(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("This field cannot be empty")
        return stripped

    @field_validator("phone")
    @classmethod
    def validate_phone_if_provided(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_phone_number(value)

    @field_validator("light_sound_team_name", "dj_artist_name", "workers_names", "notes")
    @classmethod
    def clean_optional_if_provided(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class BookingSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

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
    paid_amount: float
    balance: float
    status: BookingStatus
    light_sound_team_name: str | None
    dj_artist_name: str | None
    workers_names: str | None
    notes: str | None
    created_at: datetime


class BookingDetailResponse(BookingSummaryResponse):
    payments: list[PaymentResponse] = []
    whatsapp_status: str | None = None
    whatsapp_detail: str | None = None


class ConflictCheckResponse(BaseModel):
    has_conflict: bool
    conflicts: list[BookingSummaryResponse]


class CalendarDateMarker(BaseModel):
    count: int
    statuses: list[BookingStatus]


class CalendarResponse(BaseModel):
    month: str
    marked_dates: dict[str, CalendarDateMarker]
    bookings: list[BookingSummaryResponse]


class AgreementServiceGroup(BaseModel):
    title: str = Field(..., min_length=1, max_length=150)
    items: list[str] = Field(..., min_length=1)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Service group title cannot be empty")
        return stripped

    @field_validator("items")
    @classmethod
    def clean_items(cls, items: list[str]) -> list[str]:
        cleaned = [item.strip() for item in items if item.strip()]
        if not cleaned:
            raise ValueError("Each service group must have at least one item")
        return cleaned


class AgreementPaymentRow(BaseModel):
    description: str = Field(..., min_length=1, max_length=200)
    amount: float = Field(..., gt=0)

    @field_validator("description")
    @classmethod
    def clean_description(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Payment description cannot be empty")
        return stripped


class AgreementFormRequest(BaseModel):
    services_groups: list[AgreementServiceGroup] = Field(..., min_length=1)
    duration: str = Field(..., min_length=1, max_length=100)
    payment_rows: list[AgreementPaymentRow] = Field(..., min_length=1)
    client_provided_items: list[str] = Field(default_factory=list)
    travel_note: str = Field(default="", max_length=500)

    @field_validator("duration")
    @classmethod
    def clean_duration(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Duration cannot be empty")
        return stripped

    @field_validator("client_provided_items")
    @classmethod
    def clean_client_items(cls, items: list[str]) -> list[str]:
        return [item.strip() for item in items if item.strip()]

    @field_validator("travel_note")
    @classmethod
    def clean_travel_note(cls, value: str) -> str:
        return value.strip()


class AgreementResponse(BaseModel):
    id: int
    booking_id: int
    version: int
    form_data: dict
    pdf_url: str
    created_at: datetime


class BookingFullDetailResponse(BookingDetailResponse):
    agreements: list[AgreementResponse] = []


class GoogleBackupStatusResponse(BaseModel):
    has_client_creds: bool
    connected: bool
    google_email: str | None
    drive_folder_id: str | None
    drive_folder_name: str | None
    auto_backup_enabled: bool
    backup_interval_hours: int
    last_backup_at: datetime | None
    last_backup_status: str | None
    last_backup_file: str | None
    last_backup_error: str | None


class GoogleBackupSettingsUpdate(BaseModel):
    auto_backup_enabled: bool | None = None
    backup_interval_hours: int | None = Field(default=None, ge=1, le=168)
    drive_folder_id: str | None = Field(default=None, max_length=500)
    drive_folder_link: str | None = Field(default=None, max_length=500)
    drive_folder_name: str | None = Field(default=None, max_length=200)
    google_client_id: str | None = Field(default=None, max_length=300)
    google_client_secret: str | None = Field(default=None, max_length=300)


class GoogleDriveFolderResponse(BaseModel):
    id: str
    name: str


class GoogleDriveFolderCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)

    @field_validator("name")
    @classmethod
    def clean_folder_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Folder name cannot be empty")
        return stripped


class QuotationSection(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    items: list[str] = Field(..., min_length=1)

    @field_validator("title")
    @classmethod
    def clean_section_title(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Section title cannot be empty")
        return stripped

    @field_validator("items")
    @classmethod
    def clean_section_items(cls, items: list[str]) -> list[str]:
        cleaned = [item.strip() for item in items if item.strip()]
        if not cleaned:
            raise ValueError("Each section must have at least one item")
        return cleaned


class QuotationFormRequest(BaseModel):
    booking_id: int | None = None
    to_name: str = Field(..., min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=30)
    venue: str | None = Field(default=None, max_length=255)
    from_name: str = Field(default="Riseon Event Planners", min_length=1, max_length=200)
    sections: list[QuotationSection] = Field(..., min_length=1)
    total_label: str = Field(default="TOTAL COMBO AMOUNT (MRP):", min_length=1, max_length=150)
    total_amount: float = Field(..., gt=0)
    note: str | None = Field(default=None, max_length=1500)

    @field_validator("to_name", "from_name", "total_label")
    @classmethod
    def strip_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("This field cannot be empty")
        return stripped

    @field_validator("phone")
    @classmethod
    def clean_optional_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            return None
        return validate_phone_number(stripped)

    @field_validator("venue", "note")
    @classmethod
    def clean_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class QuotationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    quotation_no: str
    booking_id: int | None
    to_name: str
    phone: str | None = None
    venue: str | None = None
    from_name: str
    sections: list[QuotationSection]
    total_label: str
    total_amount: float
    note: str | None
    pdf_url: str
    converted_at: datetime | None = None
    created_at: datetime


class DashboardResponse(BaseModel):
    current_month: str
    month_label: str
    month_bookings_count: int
    month_cancelled_count: int
    month_total_amount: float
    month_paid_amount: float
    month_balance: float
    overall_bookings_count: int
    overall_total_amount: float
    overall_paid_amount: float
    overall_balance: float
    upcoming_bookings: list[BookingSummaryResponse]


TokenResponse.model_rebuild()
