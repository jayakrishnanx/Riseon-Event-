import io
from pathlib import Path
from fastapi.testclient import TestClient
import httpx
from openpyxl import load_workbook

from app.config import Settings
from app.database import normalize_database_url
from app.services.gdrive_backup import (
    EXCEL_MIME_TYPE,
    create_database_snapshot,
    get_or_create_backup_config,
)


def test_normalize_postgres_and_vercel_settings(monkeypatch):
    assert (
        normalize_database_url("postgres://user:pass@host/db")
        == "postgresql+psycopg://user:pass@host/db"
    )
    assert (
        normalize_database_url("postgresql://user:pass@host/db?sslmode=require")
        == "postgresql+psycopg://user:pass@host/db?sslmode=require"
    )

    monkeypatch.setenv("POSTGRES_URL", "postgres://neon_user:secret@ep-1.aws.neon.tech/neondb")
    monkeypatch.setenv("VERCEL", "1")
    cfg = Settings(_env_file=None)
    assert cfg.database_url == "postgres://neon_user:secret@ep-1.aws.neon.tech/neondb"
    assert cfg.is_serverless is True
    assert "riseon_generated_agreements" in str(cfg.resolved_agreements_dir)
    assert cfg.sqlite_db_file is None


def test_ephemeral_pdf_rebuild_after_disk_wipe(
    client: TestClient, auth_headers: dict[str, str], db_session, test_settings: Settings
):
    booking_res = client.post(
        "/api/bookings",
        json={
            "customer_name": "Disk Wipe Client",
            "phone": "9998887776",
            "event_date": "2026-12-31",
            "start_time": "18:00:00",
            "end_time": "22:00:00",
            "location": "Kochi",
            "services": "DJ + Lights",
            "total_amount": 20000,
            "status": "Confirmed",
            "advance_amount": 0,
        },
        headers=auth_headers,
    )
    booking_id = booking_res.json()["id"]

    agr_res = client.post(
        f"/api/bookings/{booking_id}/agreement",
        json={
            "services_groups": [{"title": "DJ", "items": ["Console"]}],
            "duration": "4 hours",
            "payment_rows": [{"description": "DJ Setup", "amount": 20000}],
            "client_provided_items": [],
            "travel_note": "Included",
        },
        headers=auth_headers,
    )
    agr_id = agr_res.json()["id"]

    q_res = client.post(
        "/api/quotations",
        json={
            "to_name": "College Fest",
            "from_name": "Riseon Event Planners",
            "sections": [{"title": "SOUND", "items": ["Dual Bass"]}],
            "total_label": "TOTAL:",
            "total_amount": 50000,
            "note": None,
        },
        headers=auth_headers,
    )
    q_id = q_res.json()["id"]

    for pdf_file in Path(test_settings.resolved_agreements_dir).rglob("*.pdf"):
        pdf_file.unlink()

    agr_pdf = client.get(f"/api/agreements/{agr_id}/pdf", headers=auth_headers)
    assert agr_pdf.status_code == 200
    assert agr_pdf.content.startswith(b"%PDF")

    q_pdf = client.get(f"/api/quotations/{q_id}/pdf", headers=auth_headers)
    assert q_pdf.status_code == 200
    assert q_pdf.content.startswith(b"%PDF")

    # Test Excel (.xlsx) snapshot generation when using external DB (no sqlite file).
    pg_like = Settings(database_url="postgresql+psycopg://user:pass@localhost/db")
    snap_bytes, snap_name, media_type = create_database_snapshot(db_session, pg_like)
    assert snap_name.startswith("Riseon Backup - ") and snap_name.endswith(".xlsx")
    assert media_type == EXCEL_MIME_TYPE
    wb = load_workbook(io.BytesIO(snap_bytes))
    assert wb.sheetnames == ["Bookings", "Payments", "Quotations", "Agreements"]
    assert wb["Bookings"].max_row >= 2
    assert wb["Quotations"].max_row >= 2
    assert wb["Agreements"].max_row >= 2


def test_serverless_synchronous_gdrive_backup(
    client: TestClient,
    auth_headers: dict[str, str],
    db_session,
    test_settings: Settings,
    monkeypatch,
):
    monkeypatch.setenv("VERCEL", "1")
    test_settings.google_client_id = "cid"
    test_settings.google_client_secret = "csec"
    cfg = get_or_create_backup_config(db_session, test_settings)
    cfg.google_refresh_token = "tok"
    cfg.drive_folder_id = "folder_vercel"
    cfg.auto_backup_enabled = True
    db_session.commit()

    calls: list[str] = []
    orig_client = httpx.Client

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(f"{request.method} {request.url}")
        url = str(request.url)
        if "oauth2.googleapis.com/token" in url:
            return httpx.Response(200, json={"access_token": "acc"})
        if "/drive/v3/files/folder_vercel" in url:
            return httpx.Response(200, json={"id": "folder_vercel", "name": "Backup"})
        if "/upload/drive/v3/files" in url:
            return httpx.Response(200, json={"id": "f1", "name": "uploaded.db"})
        if "/drive/v3/files" in url:
            return httpx.Response(200, json={"files": []})
        return httpx.Response(404)

    monkeypatch.setattr(
        "app.services.gdrive_backup.httpx.Client",
        lambda *args, **kwargs: orig_client(transport=httpx.MockTransport(handler)),
    )

    res = client.post(
        "/api/bookings",
        json={
            "customer_name": "Serverless Backup",
            "phone": "9876543211",
            "event_date": "2026-12-28",
            "start_time": "10:00:00",
            "end_time": "14:00:00",
            "location": "Aluva",
            "services": "Sound",
            "total_amount": 15000,
            "status": "Confirmed",
            "advance_amount": 2000,
        },
        headers=auth_headers,
    )
    assert res.status_code == 201
    assert any("/upload/drive/v3/files" in c for c in calls)

    # Deferred booking save skips blocking Drive upload; background auto-sync triggers it.
    calls.clear()
    deferred_res = client.post(
        "/api/bookings",
        json={
            "customer_name": "Fast Booking",
            "phone": "9876543212",
            "event_date": "2026-12-29",
            "start_time": "10:00:00",
            "end_time": "14:00:00",
            "location": "Kochi",
            "services": "Sound",
            "total_amount": 12000,
            "status": "Confirmed",
            "advance_amount": 1000,
        },
        headers={**auth_headers, "X-Defer-Backup": "1"},
    )
    assert deferred_res.status_code == 201
    assert not any("/upload/drive/v3/files" in c for c in calls)

    sync_res = client.post("/api/backup/google/auto-sync", headers=auth_headers)
    assert sync_res.status_code == 200
    assert sync_res.json() == {"backed_up": True}
    assert any("/upload/drive/v3/files" in c for c in calls)
