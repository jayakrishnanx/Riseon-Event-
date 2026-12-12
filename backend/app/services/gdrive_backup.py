import asyncio
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import io
import json
import logging
from pathlib import Path
import re
import sqlite3
import tempfile
import threading
import time as time_mod
from urllib.parse import urlencode
import uuid
import httpx
import jwt
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.services.storage import FirestoreStore, SqlStore, StorageBackend, as_store


logger = logging.getLogger(__name__)
_backup_lock = threading.Lock()
_ORIGINAL_HTTPX_CLIENT = httpx.Client
_GDRIVE_HTTP_LOCK = threading.Lock()
_SHARED_GDRIVE_CLIENT: httpx.Client | None = None
_DRIVE_ACCESS_TOKEN_CACHE: dict[tuple[str, str], tuple[str, float]] = {}


@contextmanager
def _gdrive_http_client(http_client: httpx.Client | None = None, timeout: float = 30.0):
    global _SHARED_GDRIVE_CLIENT
    if http_client is not None:
        yield http_client
        return
    if httpx.Client is _ORIGINAL_HTTPX_CLIENT:
        if _SHARED_GDRIVE_CLIENT is None or _SHARED_GDRIVE_CLIENT.is_closed:
            with _GDRIVE_HTTP_LOCK:
                if _SHARED_GDRIVE_CLIENT is None or _SHARED_GDRIVE_CLIENT.is_closed:
                    _SHARED_GDRIVE_CLIENT = _ORIGINAL_HTTPX_CLIENT(
                        timeout=timeout,
                        limits=httpx.Limits(
                            max_keepalive_connections=6,
                            max_connections=12,
                        ),
                    )
        yield _SHARED_GDRIVE_CLIENT
        return
    with httpx.Client(timeout=timeout) as patched_client:
        yield patched_client
IST_TZ = timezone(timedelta(hours=5, minutes=30))
EXCEL_MIME_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"
GOOGLE_DRIVE_FILES_URL = "https://www.googleapis.com/drive/v3/files"
GOOGLE_DRIVE_UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive https://www.googleapis.com/auth/userinfo.email"
DEFAULT_FOLDER_NAME = "Riseon Event Backups"

DRIVE_FOLDER_URL_RE = re.compile(r"/folders/([a-zA-Z0-9_-]+)")
DRIVE_OPEN_ID_RE = re.compile(r"[?&]id=([a-zA-Z0-9_-]+)")
DRIVE_RAW_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{10,}$")


def extract_drive_folder_id(link_or_id: str | None) -> str | None:
    """Extract a Google Drive folder ID from a Drive folder URL or raw ID."""
    if not link_or_id:
        return None
    raw = link_or_id.strip()
    if not raw:
        return None
    m = DRIVE_FOLDER_URL_RE.search(raw)
    if m:
        return m.group(1)
    m = DRIVE_OPEN_ID_RE.search(raw)
    if m:
        return m.group(1)
    if DRIVE_RAW_ID_RE.match(raw):
        return raw
    raise ValueError(
        "Enter a valid Google Drive folder link (e.g. https://drive.google.com/drive/folders/...)"
    )

_debounce_task: asyncio.Task | None = None


def get_or_create_backup_config(
    db_or_store: Session | StorageBackend, settings: Settings
):
    return as_store(db_or_store).get_or_create_backup_config(settings)


def resolve_google_client_creds(cfg, settings: Settings) -> tuple[str, str]:
    """Return (client_id, client_secret) from Settings DB row or .env fallback."""
    client_id = (cfg.google_client_id or settings.google_client_id or "").strip()
    client_secret = (cfg.google_client_secret or settings.google_client_secret or "").strip()
    return client_id, client_secret


def create_sqlite_snapshot_bytes(db_file: Path) -> bytes:
    """Create a consistent SQLite snapshot using sqlite3.backup()."""
    tmp = tempfile.NamedTemporaryFile(prefix="riseon_snap_", suffix=".db", delete=False)
    tmp_path = Path(tmp.name)
    tmp.close()
    try:
        src_conn = sqlite3.connect(str(db_file))
        dst_conn = sqlite3.connect(str(tmp_path))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()
        return tmp_path.read_bytes()
    finally:
        tmp_path.unlink(missing_ok=True)


def format_backup_timestamp_ist(dt: datetime | None = None) -> str:
    """Format timestamp in IST like '12 Dec 2026, 12.21 am' for Drive filenames."""
    current = dt or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    local_dt = current.astimezone(IST_TZ)
    date_part = local_dt.strftime("%d %b %Y")
    hour_12 = local_dt.strftime("%I").lstrip("0") or "12"
    minute = local_dt.strftime("%M")
    ampm = local_dt.strftime("%p").lower()
    return f"{date_part}, {hour_12}.{minute} {ampm}"


def _write_excel_sheet(
    ws, headers: list[str], rows: list[list], currency_cols: set[int] | None = None
) -> None:
    currency_cols = currency_cols or set()
    header_fill = PatternFill(start_color="1D2A3A", end_color="1D2A3A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=11)
    header_align = Alignment(horizontal="left", vertical="center")

    ws.append(headers)
    ws.freeze_panes = "A2"
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = header_align

    for row_values in rows:
        ws.append(row_values)

    for row_idx in range(2, len(rows) + 2):
        for col_idx in currency_cols:
            cell = ws.cell(row=row_idx, column=col_idx)
            if isinstance(cell.value, (int, float)):
                cell.number_format = "#,##0.00"

    for col_idx, header in enumerate(headers, start=1):
        max_len = len(str(header))
        for row_idx in range(2, len(rows) + 2):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val is not None:
                first_line = str(val).splitlines()[0] if str(val) else ""
                max_len = max(max_len, len(first_line))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 4, 12), 46)


def create_excel_snapshot_bytes(db_or_store: Session | StorageBackend) -> bytes:
    """Export bookings, payments, quotations, and agreements as an .xlsx workbook."""
    payload = as_store(db_or_store).export_snapshot_dict()
    bookings = payload.get("bookings", [])
    payments = payload.get("payments", [])
    agreements = payload.get("agreements", [])
    quotations = payload.get("quotations", [])

    booking_by_id = {b["id"]: b for b in bookings}
    paid_by_booking: dict[int, float] = {}
    for p in payments:
        bid = p["booking_id"]
        paid_by_booking[bid] = round(paid_by_booking.get(bid, 0.0) + float(p["amount"]), 2)

    wb = Workbook()

    # Sheet 1: Bookings
    ws_bookings = wb.active
    ws_bookings.title = "Bookings"
    booking_rows = []
    for b in bookings:
        total = float(b["total_amount"])
        paid = paid_by_booking.get(b["id"], 0.0)
        balance = round(total - paid, 2)
        booking_rows.append(
            [
                b["booking_no"],
                b["customer_name"],
                b["phone"],
                b["event_date"],
                b["start_time"][:5],
                b["end_time"][:5],
                b["location"],
                b["services"],
                total,
                paid,
                balance,
                b["status"],
                b.get("light_sound_team_name") or "",
                b.get("dj_artist_name") or "",
                b.get("workers_names") or "",
                b.get("notes") or "",
                b.get("created_at") or "",
            ]
        )
    _write_excel_sheet(
        ws_bookings,
        [
            "Booking No",
            "Customer Name",
            "Phone",
            "Event Date",
            "Start Time",
            "End Time",
            "Location",
            "Services",
            "Total Amount (₹)",
            "Paid Amount (₹)",
            "Balance (₹)",
            "Status",
            "Light & Sound Team",
            "DJ Artist",
            "Workers",
            "Notes",
            "Created At",
        ],
        booking_rows,
        currency_cols={9, 10, 11},
    )

    # Sheet 2: Payments
    ws_payments = wb.create_sheet("Payments")
    payment_rows = []
    for p in payments:
        bk = booking_by_id.get(p["booking_id"], {})
        payment_rows.append(
            [
                p["id"],
                bk.get("booking_no", f"#{p['booking_id']}"),
                bk.get("customer_name", ""),
                float(p["amount"]),
                p["method"],
                p["paid_on"],
                p.get("note") or "",
            ]
        )
    _write_excel_sheet(
        ws_payments,
        ["Payment ID", "Booking No", "Customer Name", "Amount (₹)", "Method", "Paid On", "Note"],
        payment_rows,
        currency_cols={4},
    )

    # Sheet 3: Quotations
    ws_quotations = wb.create_sheet("Quotations")
    quotation_rows = []
    for q in quotations:
        bk = booking_by_id.get(q.get("booking_id"), {}) if q.get("booking_id") else {}
        sec_summary = " | ".join(
            f"{sec.get('title', '')}: {', '.join(sec.get('items', []))}"
            for sec in (q.get("sections") or [])
        )
        quotation_rows.append(
            [
                q["quotation_no"],
                q["to_name"],
                q["from_name"],
                q["total_label"],
                float(q["total_amount"]),
                sec_summary,
                q.get("note") or "",
                bk.get("booking_no", ""),
                q.get("created_at") or "",
            ]
        )
    _write_excel_sheet(
        ws_quotations,
        [
            "Quotation No",
            "To",
            "From",
            "Total Label",
            "Total Amount (₹)",
            "Sections & Items",
            "Note",
            "Linked Booking",
            "Created At",
        ],
        quotation_rows,
        currency_cols={5},
    )

    # Sheet 4: Agreements
    ws_agreements = wb.create_sheet("Agreements")
    agreement_rows = []
    for a in agreements:
        bk = booking_by_id.get(a["booking_id"], {})
        fd = a.get("form_data") or {}
        agreement_rows.append(
            [
                bk.get("booking_no", fd.get("booking_no", "")),
                bk.get("customer_name", fd.get("client_name", "")),
                f"v{a['version']}",
                fd.get("duration", ""),
                float(fd.get("total_amount", 0) or 0),
                float(fd.get("advance_paid", 0) or 0),
                float(fd.get("remaining_balance", 0) or 0),
                fd.get("travel_note", ""),
                a.get("created_at") or "",
            ]
        )
    _write_excel_sheet(
        ws_agreements,
        [
            "Booking No",
            "Customer Name",
            "Version",
            "Duration",
            "Total Amount (₹)",
            "Advance Paid (₹)",
            "Remaining Balance (₹)",
            "Travel Note",
            "Created At",
        ],
        agreement_rows,
        currency_cols={5, 6, 7},
    )

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def create_database_snapshot(
    db_or_store: Session | StorageBackend, settings: Settings
) -> tuple[bytes, str, str]:
    """Return (snapshot_bytes, filename, media_type) for SQLite or Excel (Firebase/Postgres)."""
    store = as_store(db_or_store)
    if isinstance(store, SqlStore):
        store.db.commit()
    label = format_backup_timestamp_ist()
    if not settings.firebase_enabled:
        db_file = settings.sqlite_db_file
        if db_file is not None and db_file.exists():
            return (
                create_sqlite_snapshot_bytes(db_file),
                f"Riseon Backup - {label}.db",
                "application/octet-stream",
            )
        if db_file is not None:
            raise RuntimeError("SQLite database file not found.")
    return (
        create_excel_snapshot_bytes(store),
        f"Riseon Backup - {label}.xlsx",
        EXCEL_MIME_TYPE,
    )


def create_oauth_state(settings: Settings, redirect_uri: str) -> str:
    payload = {
        "purpose": "gdrive_oauth",
        "redirect_uri": redirect_uri,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def verify_oauth_state(state: str, settings: Settings) -> str:
    payload = jwt.decode(
        state, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
    )
    if payload.get("purpose") != "gdrive_oauth" or not payload.get("redirect_uri"):
        raise ValueError("Invalid OAuth state")
    return str(payload["redirect_uri"])


def build_google_auth_url(
    client_id: str, settings: Settings, redirect_uri: str
) -> str:
    """Build Google OAuth2 URL that always lets the client choose their Google account."""
    state = create_oauth_state(settings, redirect_uri)
    params = {
        "client_id": client_id.strip(),
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": DRIVE_SCOPE,
        "access_type": "offline",
        "prompt": "select_account consent",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


def exchange_code_for_tokens(
    *,
    code: str,
    redirect_uri: str,
    client_id: str,
    client_secret: str,
    http_client: httpx.Client | None = None,
) -> tuple[str, str | None]:
    """Exchange OAuth code for (refresh_token, user_email)."""
    close_client = http_client is None
    client = http_client or httpx.Client(timeout=20.0)
    try:
        token_res = client.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": client_id.strip(),
                "client_secret": client_secret.strip(),
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        token_res.raise_for_status()
        token_data = token_res.json()
        refresh_token = token_data.get("refresh_token")
        access_token = token_data.get("access_token")
        if not refresh_token:
            raise RuntimeError(
                "Google did not return a refresh token. Remove app access in your Google Account and reconnect."
            )

        email = None
        if access_token:
            user_res = client.get(
                GOOGLE_USERINFO_URL,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if user_res.status_code == 200:
                email = user_res.json().get("email")

        return refresh_token, email
    finally:
        if close_client:
            client.close()


def _refresh_access_token(
    *,
    refresh_token: str,
    client_id: str,
    client_secret: str,
    client: httpx.Client,
) -> str:
    cache_key = (client_id.strip(), refresh_token)
    if httpx.Client is _ORIGINAL_HTTPX_CLIENT:
        now = time_mod.time()
        with _GDRIVE_HTTP_LOCK:
            cached = _DRIVE_ACCESS_TOKEN_CACHE.get(cache_key)
            if cached and cached[1] > now:
                return cached[0]

    res = client.post(
        GOOGLE_TOKEN_URL,
        data={
            "client_id": client_id.strip(),
            "client_secret": client_secret.strip(),
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
    )
    res.raise_for_status()
    body = res.json()
    access_token = body.get("access_token")
    if not access_token:
        raise RuntimeError("Failed to refresh Google Drive access token")
    if httpx.Client is _ORIGINAL_HTTPX_CLIENT:
        expires_in = int(body.get("expires_in", 3600))
        with _GDRIVE_HTTP_LOCK:
            _DRIVE_ACCESS_TOKEN_CACHE[cache_key] = (
                access_token,
                time_mod.time() + max(60, expires_in - 120),
            )
    return access_token


def _ensure_drive_folder(
    *,
    access_token: str,
    existing_folder_id: str | None,
    existing_folder_name: str | None,
    client: httpx.Client,
) -> tuple[str, str]:
    if existing_folder_id and existing_folder_name:
        return existing_folder_id, existing_folder_name

    headers = {"Authorization": f"Bearer {access_token}"}
    if existing_folder_id:
        check = client.get(
            f"{GOOGLE_DRIVE_FILES_URL}/{existing_folder_id}",
            params={"fields": "id,name,trashed"},
            headers=headers,
        )
        if check.status_code == 200 and not check.json().get("trashed"):
            data = check.json()
            return existing_folder_id, data.get("name") or existing_folder_name or DEFAULT_FOLDER_NAME

    search = client.get(
        GOOGLE_DRIVE_FILES_URL,
        params={
            "q": (
                f"name='{DEFAULT_FOLDER_NAME}' and "
                "mimeType='application/vnd.google-apps.folder' and trashed=false"
            ),
            "fields": "files(id,name)",
            "pageSize": 1,
        },
        headers=headers,
    )
    search.raise_for_status()
    files = search.json().get("files", [])
    if files:
        return files[0]["id"], files[0].get("name", DEFAULT_FOLDER_NAME)

    created = client.post(
        GOOGLE_DRIVE_FILES_URL,
        headers={**headers, "Content-Type": "application/json"},
        json={
            "name": DEFAULT_FOLDER_NAME,
            "mimeType": "application/vnd.google-apps.folder",
        },
    )
    created.raise_for_status()
    created_data = created.json()
    return created_data["id"], created_data.get("name", DEFAULT_FOLDER_NAME)


def list_drive_folders(
    db: Session,
    settings: Settings,
    http_client: httpx.Client | None = None,
) -> list[dict[str, str]]:
    """List Google Drive folders accessible to this connected account."""
    cfg = get_or_create_backup_config(db, settings)
    if not cfg.google_refresh_token:
        raise RuntimeError("Google Drive is not connected.")
    client_id, client_secret = resolve_google_client_creds(cfg, settings)
    if not client_id or not client_secret:
        raise RuntimeError("Google OAuth Client ID and Secret are not configured.")

    close_client = http_client is None
    client = http_client or httpx.Client(timeout=20.0)
    try:
        access_token = _refresh_access_token(
            refresh_token=cfg.google_refresh_token,
            client_id=client_id,
            client_secret=client_secret,
            client=client,
        )
        res = client.get(
            GOOGLE_DRIVE_FILES_URL,
            params={
                "q": "mimeType='application/vnd.google-apps.folder' and trashed=false",
                "orderBy": "name",
                "fields": "files(id,name)",
                "pageSize": 50,
            },
            headers={"Authorization": f"Bearer {access_token}"},
        )
        res.raise_for_status()
        return [
            {"id": f["id"], "name": f["name"]}
            for f in res.json().get("files", [])
            if f.get("id") and f.get("name")
        ]
    finally:
        if close_client:
            client.close()


def create_drive_folder_and_select(
    db: Session,
    settings: Settings,
    folder_name: str,
    http_client: httpx.Client | None = None,
) -> dict[str, str]:
    """Create a folder in the connected Google Drive and set it as the backup destination."""
    cfg = get_or_create_backup_config(db, settings)
    if not cfg.google_refresh_token:
        raise RuntimeError("Google Drive is not connected.")
    client_id, client_secret = resolve_google_client_creds(cfg, settings)
    if not client_id or not client_secret:
        raise RuntimeError("Google OAuth Client ID and Secret are not configured.")

    close_client = http_client is None
    client = http_client or httpx.Client(timeout=20.0)
    try:
        access_token = _refresh_access_token(
            refresh_token=cfg.google_refresh_token,
            client_id=client_id,
            client_secret=client_secret,
            client=client,
        )
        created = client.post(
            GOOGLE_DRIVE_FILES_URL,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
            json={
                "name": folder_name.strip(),
                "mimeType": "application/vnd.google-apps.folder",
            },
        )
        created.raise_for_status()
        data = created.json()
        updated = as_store(db).update_backup_config(
            settings,
            {
                "drive_folder_id": data["id"],
                "drive_folder_name": data.get("name", folder_name.strip()),
            },
        )
        return {"id": updated.drive_folder_id, "name": updated.drive_folder_name}
    finally:
        if close_client:
            client.close()


def resolve_drive_folder_name(
    db: Session | StorageBackend,
    settings: Settings,
    http_client: httpx.Client | None = None,
):
    """Fetch and cache the human-readable folder name from Drive when only folder_id is saved."""
    store = as_store(db)
    cfg = store.get_or_create_backup_config(settings)
    if (
        not cfg.drive_folder_id
        or cfg.drive_folder_name
        or not cfg.google_refresh_token
    ):
        return cfg
    client_id, client_secret = resolve_google_client_creds(cfg, settings)
    if not client_id or not client_secret:
        return cfg

    close_client = http_client is None
    client = http_client or httpx.Client(timeout=10.0)
    try:
        access_token = _refresh_access_token(
            refresh_token=cfg.google_refresh_token,
            client_id=client_id,
            client_secret=client_secret,
            client=client,
        )
        res = client.get(
            f"{GOOGLE_DRIVE_FILES_URL}/{cfg.drive_folder_id}",
            params={"fields": "id,name,trashed"},
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if res.status_code == 200 and not res.json().get("trashed"):
            name = (res.json().get("name") or "").strip()
            if name:
                return store.update_backup_config(settings, {"drive_folder_name": name})
    except Exception:
        pass
    finally:
        if close_client:
            client.close()
    return cfg


def _upload_multipart_file(
    *,
    access_token: str,
    folder_id: str,
    filename: str,
    file_bytes: bytes,
    client: httpx.Client,
    mime_type: str = "application/octet-stream",
) -> dict:
    boundary = f"riseon_{uuid.uuid4().hex}"
    metadata = json.dumps({"name": filename, "parents": [folder_id]}).encode("utf-8")

    body = (
        f"--{boundary}\r\n"
        f"Content-Type: application/json; charset=UTF-8\r\n\r\n"
    ).encode("utf-8") + metadata + (
        f"\r\n--{boundary}\r\n"
        f"Content-Type: {mime_type}\r\n\r\n"
    ).encode("utf-8") + file_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

    res = client.post(
        GOOGLE_DRIVE_UPLOAD_URL,
        params={"uploadType": "multipart", "fields": "id,name,createdTime"},
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": f"multipart/related; boundary={boundary}",
        },
        content=body,
    )
    res.raise_for_status()
    return res.json()


def _prune_old_backups(
    *,
    access_token: str,
    folder_id: str,
    keep_count: int,
    client: httpx.Client,
) -> None:
    if keep_count <= 0:
        return
    headers = {"Authorization": f"Bearer {access_token}"}
    res = client.get(
        GOOGLE_DRIVE_FILES_URL,
        params={
            "q": (
                f"'{folder_id}' in parents and trashed=false "
                "and mimeType!='application/vnd.google-apps.folder'"
            ),
            "orderBy": "createdTime desc",
            "fields": "files(id,name,createdTime)",
            "pageSize": 100,
        },
        headers=headers,
    )
    if res.status_code != 200:
        return
    files = res.json().get("files", [])
    for old_file in files[keep_count:]:
        client.delete(f"{GOOGLE_DRIVE_FILES_URL}/{old_file['id']}", headers=headers)


def run_google_drive_backup(
    db: Session | StorageBackend,
    settings: Settings,
    http_client: httpx.Client | None = None,
):
    """Create a database snapshot and upload it to Google Drive."""
    store = as_store(db)
    cfg = store.get_or_create_backup_config(settings)
    if not cfg.google_refresh_token:
        raise RuntimeError("Google Drive is not connected.")
    client_id, client_secret = resolve_google_client_creds(cfg, settings)
    if not client_id or not client_secret:
        raise RuntimeError("GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are not configured.")

    snapshot_bytes, filename, mime_type = create_database_snapshot(store, settings)

    try:
        with _gdrive_http_client(http_client=http_client, timeout=30.0) as client:
            access_token = _refresh_access_token(
                refresh_token=cfg.google_refresh_token,
                client_id=client_id,
                client_secret=client_secret,
                client=client,
            )
            folder_id, folder_name = _ensure_drive_folder(
                access_token=access_token,
                existing_folder_id=cfg.drive_folder_id,
                existing_folder_name=cfg.drive_folder_name,
                client=client,
            )
            uploaded = _upload_multipart_file(
                access_token=access_token,
                folder_id=folder_id,
                filename=filename,
                file_bytes=snapshot_bytes,
                client=client,
                mime_type=mime_type,
            )
            _prune_old_backups(
                access_token=access_token,
                folder_id=folder_id,
                keep_count=settings.google_backup_keep_count,
                client=client,
            )

            return store.update_backup_config(
                settings,
                {
                    "drive_folder_id": folder_id,
                    "drive_folder_name": folder_name,
                    "last_backup_at": datetime.now(timezone.utc),
                    "last_backup_status": "success",
                    "last_backup_file": uploaded.get("name", filename),
                    "last_backup_error": None,
                },
            )
    except Exception as exc:
        store.update_backup_config(
            settings,
            {
                "last_backup_at": datetime.now(timezone.utc),
                "last_backup_status": "error",
                "last_backup_error": str(exc)[:500],
            },
        )
        raise


def run_due_backup_if_needed(
    db: Session | StorageBackend,
    settings: Settings,
    http_client: httpx.Client | None = None,
) -> bool:
    """Run backup if auto-backup is enabled, connected, and interval has elapsed."""
    try:
        as_store(db).purge_expired_converted_quotations()
    except Exception:
        logger.exception("Failed purging expired converted quotations during sync")

    with _backup_lock:
        cfg = get_or_create_backup_config(db, settings)
        client_id, client_secret = resolve_google_client_creds(cfg, settings)
        if (
            not cfg.auto_backup_enabled
            or not cfg.google_refresh_token
            or not client_id
            or not client_secret
        ):
            return False

        now = datetime.now(timezone.utc)
        if cfg.last_backup_at is not None and cfg.last_backup_status == "success":
            last_at = (
                cfg.last_backup_at.replace(tzinfo=timezone.utc)
                if cfg.last_backup_at.tzinfo is None
                else cfg.last_backup_at
            )
            if now - last_at < timedelta(hours=max(1, cfg.backup_interval_hours)):
                return False

        run_google_drive_backup(db, settings, http_client=http_client)
        return True


async def google_backup_scheduler_loop(session_factory, settings: Settings) -> None:
    """Periodic background loop checking every 15 minutes for due Google Drive backups."""
    await asyncio.sleep(15)
    while True:
        try:
            def _run():
                db = session_factory()
                try:
                    run_due_backup_if_needed(db, settings)
                finally:
                    db.close()

            await asyncio.to_thread(_run)
        except Exception as exc:
            logger.warning("Scheduled Google Drive backup failed: %s", exc)
        await asyncio.sleep(900)


def run_immediate_backup_task(
    db_engine,
    settings: Settings,
    http_client: httpx.Client | None = None,
) -> bool:
    """Thread-safe immediate Google Drive backup run right after a booking/payment change."""
    with _backup_lock:
        db = None
        try:
            if settings.firebase_enabled or db_engine is None:
                store: StorageBackend = FirestoreStore(settings)
            else:
                SessionMaker = sessionmaker(
                    bind=db_engine, autoflush=False, autocommit=False, expire_on_commit=False
                )
                db = SessionMaker()
                store = SqlStore(db)
            cfg = store.get_or_create_backup_config(settings)
            client_id, client_secret = resolve_google_client_creds(cfg, settings)
            if (
                not cfg.auto_backup_enabled
                or not cfg.google_refresh_token
                or not client_id
                or not client_secret
            ):
                return False
            run_google_drive_backup(store, settings, http_client=http_client)
            return True
        except Exception as exc:
            logger.warning("Automatic Google Drive backup failed: %s", exc)
            return False
        finally:
            if db is not None:
                db.close()


def schedule_backup_after_change(
    background_tasks,
    db_or_store: Session | StorageBackend,
    settings: Settings,
    *,
    defer: bool = False,
) -> None:
    """Run or queue an immediate Google Drive backup after a DB write."""
    if defer:
        return
    store = as_store(db_or_store)
    db_engine = store.db.get_bind() if isinstance(store, SqlStore) else None
    if settings.is_serverless:
        run_immediate_backup_task(db_engine, settings)
    else:
        background_tasks.add_task(run_immediate_backup_task, db_engine, settings)
