import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import re
import sqlite3
import tempfile
import threading
from urllib.parse import urlencode
import uuid
import httpx
import jwt
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.models import Agreement, BackupConfig, Booking, Payment, Quotation


logger = logging.getLogger(__name__)
_backup_lock = threading.Lock()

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


def get_or_create_backup_config(db: Session, settings: Settings) -> BackupConfig:
    cfg = db.query(BackupConfig).first()
    if cfg is None:
        cfg = BackupConfig(
            google_refresh_token=settings.google_refresh_token.strip() or None,
            drive_folder_id=settings.google_drive_folder_id.strip() or None,
            auto_backup_enabled=True,
            backup_interval_hours=max(1, settings.google_backup_interval_hours),
        )
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    else:
        changed = False
        if not cfg.google_refresh_token and settings.google_refresh_token.strip():
            cfg.google_refresh_token = settings.google_refresh_token.strip()
            changed = True
        if not cfg.drive_folder_id and settings.google_drive_folder_id.strip():
            cfg.drive_folder_id = settings.google_drive_folder_id.strip()
            changed = True
        if changed:
            db.commit()
            db.refresh(cfg)
    return cfg


def resolve_google_client_creds(cfg: BackupConfig, settings: Settings) -> tuple[str, str]:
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


def create_json_snapshot_bytes(db: Session) -> bytes:
    """Export all bookings, payments, agreements, and quotations as UTF-8 JSON."""
    bookings = db.query(Booking).order_by(Booking.id.asc()).all()
    payments = db.query(Payment).order_by(Payment.id.asc()).all()
    agreements = db.query(Agreement).order_by(Agreement.id.asc()).all()
    quotations = db.query(Quotation).order_by(Quotation.id.asc()).all()
    cfg = db.query(BackupConfig).first()

    payload = {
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
                "from_name": q.from_name,
                "sections": q.sections,
                "total_label": q.total_label,
                "total_amount": float(q.total_amount),
                "note": q.note,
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
    return json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")


def create_database_snapshot(db: Session, settings: Settings) -> tuple[bytes, str, str]:
    """Return (snapshot_bytes, filename, media_type) for SQLite or external DBs."""
    db.commit()
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    db_file = settings.sqlite_db_file
    if db_file is not None and db_file.exists():
        return (
            create_sqlite_snapshot_bytes(db_file),
            f"riseon_backup_{timestamp}.db",
            "application/octet-stream",
        )
    if db_file is not None:
        raise RuntimeError("SQLite database file not found.")
    return (
        create_json_snapshot_bytes(db),
        f"riseon_backup_{timestamp}.json",
        "application/json",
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
    access_token = res.json().get("access_token")
    if not access_token:
        raise RuntimeError("Failed to refresh Google Drive access token")
    return access_token


def _ensure_drive_folder(
    *,
    access_token: str,
    existing_folder_id: str | None,
    existing_folder_name: str | None,
    client: httpx.Client,
) -> tuple[str, str]:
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
        cfg.drive_folder_id = data["id"]
        cfg.drive_folder_name = data.get("name", folder_name.strip())
        db.commit()
        db.refresh(cfg)
        return {"id": cfg.drive_folder_id, "name": cfg.drive_folder_name}
    finally:
        if close_client:
            client.close()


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
            "q": f"'{folder_id}' in parents and trashed=false",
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
    db: Session,
    settings: Settings,
    http_client: httpx.Client | None = None,
) -> BackupConfig:
    """Create a consistent SQLite snapshot and upload it to Google Drive."""
    cfg = get_or_create_backup_config(db, settings)
    if not cfg.google_refresh_token:
        raise RuntimeError("Google Drive is not connected.")
    client_id, client_secret = resolve_google_client_creds(cfg, settings)
    if not client_id or not client_secret:
        raise RuntimeError("GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are not configured.")

    snapshot_bytes, filename, mime_type = create_database_snapshot(db, settings)

    close_client = http_client is None
    client = http_client or httpx.Client(timeout=30.0)
    try:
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

        cfg.drive_folder_id = folder_id
        cfg.drive_folder_name = folder_name
        cfg.last_backup_at = datetime.now(timezone.utc)
        cfg.last_backup_status = "success"
        cfg.last_backup_file = uploaded.get("name", filename)
        cfg.last_backup_error = None
        db.commit()
        db.refresh(cfg)
        return cfg
    except Exception as exc:
        cfg.last_backup_at = datetime.now(timezone.utc)
        cfg.last_backup_status = "error"
        cfg.last_backup_error = str(exc)[:500]
        db.commit()
        db.refresh(cfg)
        raise
    finally:
        if close_client:
            client.close()


def run_due_backup_if_needed(
    db: Session,
    settings: Settings,
    http_client: httpx.Client | None = None,
) -> bool:
    """Run backup if auto-backup is enabled, connected, and interval has elapsed."""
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
    if cfg.last_backup_at is not None:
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
    SessionMaker = sessionmaker(
        bind=db_engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    with _backup_lock:
        db = SessionMaker()
        try:
            cfg = get_or_create_backup_config(db, settings)
            client_id, client_secret = resolve_google_client_creds(cfg, settings)
            if (
                not cfg.auto_backup_enabled
                or not cfg.google_refresh_token
                or not client_id
                or not client_secret
            ):
                return False
            run_google_drive_backup(db, settings, http_client=http_client)
            return True
        except Exception as exc:
            logger.warning("Automatic Google Drive backup failed: %s", exc)
            return False
        finally:
            db.close()


def schedule_backup_after_change(
    background_tasks, db: Session, settings: Settings
) -> None:
    """Run or queue an immediate Google Drive backup after a DB write."""
    if settings.is_serverless:
        run_immediate_backup_task(db.get_bind(), settings)
    else:
        background_tasks.add_task(run_immediate_backup_task, db.get_bind(), settings)
