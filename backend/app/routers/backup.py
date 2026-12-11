from datetime import datetime
from pathlib import Path
import tempfile
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.auth import get_current_owner
from app.config import Settings, get_settings
from app.database import get_db
from app.models import BackupConfig, Owner
from app.schemas import (
    GoogleBackupSettingsUpdate,
    GoogleBackupStatusResponse,
    GoogleDriveFolderCreate,
    GoogleDriveFolderResponse,
)
from app.services.gdrive_backup import (
    build_google_auth_url,
    create_drive_folder_and_select,
    create_sqlite_snapshot_bytes,
    exchange_code_for_tokens,
    extract_drive_folder_id,
    get_or_create_backup_config,
    list_drive_folders,
    resolve_google_client_creds,
    run_google_drive_backup,
    verify_oauth_state,
)


router = APIRouter(prefix="/api/backup", tags=["Backup"])


def _remove_temp_file(path: str) -> None:
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        pass


def _serialize_status(cfg: BackupConfig, settings: Settings) -> GoogleBackupStatusResponse:
    client_id, client_secret = resolve_google_client_creds(cfg, settings)
    return GoogleBackupStatusResponse(
        has_client_creds=bool(client_id and client_secret),
        connected=bool(cfg.google_refresh_token),
        google_email=cfg.google_email,
        drive_folder_id=cfg.drive_folder_id,
        drive_folder_name=cfg.drive_folder_name,
        auto_backup_enabled=cfg.auto_backup_enabled,
        backup_interval_hours=cfg.backup_interval_hours,
        last_backup_at=cfg.last_backup_at,
        last_backup_status=cfg.last_backup_status,
        last_backup_file=cfg.last_backup_file,
        last_backup_error=cfg.last_backup_error,
    )


def _resolve_redirect_uri(request: Request, settings: Settings) -> str:
    if settings.google_redirect_uri.strip():
        return settings.google_redirect_uri.strip()
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    host = request.headers.get("x-forwarded-host", request.headers.get("host", "localhost:8000"))
    return f"{proto}://{host}/api/backup/google/callback"


@router.get("")
def download_database_backup(
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _owner: Owner = Depends(get_current_owner),
):
    """Create a consistent SQLite snapshot and return it for download."""
    db_file = settings.sqlite_db_file
    if db_file is None or not db_file.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="SQLite database file not found",
        )

    db.commit()
    snapshot_bytes = create_sqlite_snapshot_bytes(db_file)
    tmp = tempfile.NamedTemporaryFile(prefix="riseon_backup_", suffix=".db", delete=False)
    tmp.write(snapshot_bytes)
    tmp_path = tmp.name
    tmp.close()

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    background_tasks.add_task(_remove_temp_file, tmp_path)
    return FileResponse(
        path=tmp_path,
        media_type="application/octet-stream",
        filename=f"riseon_backup_{timestamp}.db",
    )


@router.get("/google/status", response_model=GoogleBackupStatusResponse)
def get_google_backup_status(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _owner: Owner = Depends(get_current_owner),
) -> GoogleBackupStatusResponse:
    cfg = get_or_create_backup_config(db, settings)
    return _serialize_status(cfg, settings)


@router.put("/google/settings", response_model=GoogleBackupStatusResponse)
def update_google_backup_settings(
    payload: GoogleBackupSettingsUpdate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _owner: Owner = Depends(get_current_owner),
) -> GoogleBackupStatusResponse:
    cfg = get_or_create_backup_config(db, settings)
    if payload.auto_backup_enabled is not None:
        cfg.auto_backup_enabled = payload.auto_backup_enabled
    if payload.backup_interval_hours is not None:
        cfg.backup_interval_hours = payload.backup_interval_hours

    folder_input = (
        payload.drive_folder_link
        if payload.drive_folder_link is not None
        else payload.drive_folder_id
    )
    if folder_input is not None:
        try:
            extracted_id = extract_drive_folder_id(folder_input)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc
        cfg.drive_folder_id = extracted_id
        if payload.drive_folder_name is None:
            cfg.drive_folder_name = None

    if payload.drive_folder_name is not None:
        cfg.drive_folder_name = payload.drive_folder_name.strip() or None
    if payload.google_client_id is not None:
        cfg.google_client_id = payload.google_client_id.strip() or None
    if payload.google_client_secret is not None:
        cfg.google_client_secret = payload.google_client_secret.strip() or None
    db.commit()
    db.refresh(cfg)
    return _serialize_status(cfg, settings)


@router.post("/google/auth-url")
def get_google_auth_url(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _owner: Owner = Depends(get_current_owner),
) -> dict[str, str]:
    cfg = get_or_create_backup_config(db, settings)
    client_id, client_secret = resolve_google_client_creds(cfg, settings)
    if not client_id or not client_secret:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Set Google Client ID and Client Secret in Settings or backend/.env first.",
        )
    redirect_uri = _resolve_redirect_uri(request, settings)
    return {"auth_url": build_google_auth_url(client_id, settings, redirect_uri)}


@router.get("/google/callback", include_in_schema=False)
def google_oauth_callback(
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    if error or not code or not state:
        return RedirectResponse(url="/settings?gdrive=error")

    cfg = get_or_create_backup_config(db, settings)
    client_id, client_secret = resolve_google_client_creds(cfg, settings)
    if not client_id or not client_secret:
        return RedirectResponse(url="/settings?gdrive=error")

    try:
        redirect_uri = verify_oauth_state(state, settings)
        refresh_token, email = exchange_code_for_tokens(
            code=code,
            redirect_uri=redirect_uri,
            client_id=client_id,
            client_secret=client_secret,
        )
    except Exception:
        return RedirectResponse(url="/settings?gdrive=error")

    # Reset folder when switching to a different Google account so folder belongs to selected Drive
    if email and cfg.google_email and email != cfg.google_email:
        cfg.drive_folder_id = None
        cfg.drive_folder_name = None

    cfg.google_refresh_token = refresh_token
    if email:
        cfg.google_email = email
    cfg.last_backup_error = None
    db.commit()

    try:
        run_google_drive_backup(db, settings)
    except Exception:
        pass

    return RedirectResponse(url="/settings?gdrive=connected")


@router.get("/google/folders", response_model=list[GoogleDriveFolderResponse])
def get_google_drive_folders(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _owner: Owner = Depends(get_current_owner),
) -> list[GoogleDriveFolderResponse]:
    try:
        folders = list_drive_folders(db, settings)
        return [GoogleDriveFolderResponse(**f) for f in folders]
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not list Google Drive folders: {exc}",
        ) from exc


@router.post("/google/folders", response_model=GoogleDriveFolderResponse, status_code=status.HTTP_201_CREATED)
def create_google_drive_folder(
    payload: GoogleDriveFolderCreate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _owner: Owner = Depends(get_current_owner),
) -> GoogleDriveFolderResponse:
    try:
        folder = create_drive_folder_and_select(db, settings, payload.name)
        return GoogleDriveFolderResponse(**folder)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not create Google Drive folder: {exc}",
        ) from exc


@router.post("/google/now", response_model=GoogleBackupStatusResponse)
def backup_to_google_now(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _owner: Owner = Depends(get_current_owner),
) -> GoogleBackupStatusResponse:
    try:
        cfg = run_google_drive_backup(db, settings)
        return _serialize_status(cfg, settings)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Google Drive backup failed: {exc}",
        ) from exc


@router.post("/google/disconnect", response_model=GoogleBackupStatusResponse)
def disconnect_google_drive(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _owner: Owner = Depends(get_current_owner),
) -> GoogleBackupStatusResponse:
    cfg = get_or_create_backup_config(db, settings)
    cfg.google_refresh_token = None
    cfg.google_email = None
    cfg.drive_folder_id = None
    cfg.drive_folder_name = None
    db.commit()
    db.refresh(cfg)
    return _serialize_status(cfg, settings)
