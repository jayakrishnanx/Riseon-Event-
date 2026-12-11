from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse
from fastapi.testclient import TestClient
import httpx

from app.config import Settings
from app.services.gdrive_backup import (
    create_drive_folder_and_select,
    exchange_code_for_tokens,
    get_or_create_backup_config,
    list_drive_folders,
    run_due_backup_if_needed,
    run_google_drive_backup,
)


def _mock_google_transport(calls: list[dict]):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append({"method": request.method, "url": str(request.url)})
        url = str(request.url)

        if url == "https://oauth2.googleapis.com/token":
            body = request.content.decode("utf-8")
            if "authorization_code" in body:
                return httpx.Response(
                    200,
                    json={
                        "access_token": "mock-access-token",
                        "refresh_token": "mock-refresh-token",
                    },
                )
            return httpx.Response(200, json={"access_token": "mock-access-token"})

        if url.startswith("https://www.googleapis.com/oauth2/v2/userinfo"):
            return httpx.Response(200, json={"email": "client.selected@gmail.com"})

        if url.startswith("https://www.googleapis.com/drive/v3/files/folder_custom"):
            return httpx.Response(
                200,
                json={"id": "folder_custom", "name": "Custom Client Folder", "trashed": False},
            )

        if url.startswith("https://www.googleapis.com/drive/v3/files"):
            if request.method == "GET" and "parents" not in url and "mimeType" in url:
                if "name='Riseon Event Backups'" in url:
                    return httpx.Response(200, json={"files": []})
                return httpx.Response(
                    200,
                    json={
                        "files": [
                            {"id": "folder_1", "name": "Riseon Backups 2026"},
                            {"id": "folder_2", "name": "Diary Archive"},
                        ]
                    },
                )
            if request.method == "POST":
                return httpx.Response(
                    200, json={"id": "folder_custom", "name": "Custom Client Folder"}
                )
            if request.method == "GET" and "parents" in url:
                return httpx.Response(
                    200,
                    json={
                        "files": [
                            {"id": "f_new", "name": "riseon_backup_3.db"},
                            {"id": "f_mid", "name": "riseon_backup_2.db"},
                            {"id": "f_old", "name": "riseon_backup_1.db"},
                        ]
                    },
                )
            if request.method == "DELETE":
                return httpx.Response(204)

        if url.startswith("https://www.googleapis.com/upload/drive/v3/files"):
            assert b"SQLite format 3\x00" in request.content
            return httpx.Response(
                200,
                json={"id": "file_abc", "name": "riseon_backup_uploaded.db"},
            )

        return httpx.Response(404, json={"error": "unexpected"})

    return httpx.MockTransport(handler)


def test_google_backup_status_and_settings_including_client_creds(
    client: TestClient, auth_headers: dict[str, str], test_settings: Settings
):
    status_res = client.get("/api/backup/google/status", headers=auth_headers)
    assert status_res.status_code == 200
    body = status_res.json()
    assert body["has_client_creds"] is False
    assert body["connected"] is False

    upd = client.put(
        "/api/backup/google/settings",
        json={
            "auto_backup_enabled": False,
            "backup_interval_hours": 12,
            "drive_folder_link": "https://drive.google.com/drive/u/0/folders/1AbCDefGhiJK_lmnOPQ?usp=sharing",
            "google_client_id": "saved-in-db-client-id",
            "google_client_secret": "saved-in-db-secret",
        },
        headers=auth_headers,
    )
    assert upd.status_code == 200
    assert upd.json()["has_client_creds"] is True
    assert upd.json()["drive_folder_id"] == "1AbCDefGhiJK_lmnOPQ"
    assert upd.json()["auto_backup_enabled"] is False
    assert upd.json()["backup_interval_hours"] == 12

    bad_link = client.put(
        "/api/backup/google/settings",
        json={"drive_folder_link": "not a link"},
        headers=auth_headers,
    )
    assert bad_link.status_code == 422


def test_google_drive_account_chooser_folder_selection_and_scheduler(
    client: TestClient,
    auth_headers: dict[str, str],
    db_session,
    test_settings: Settings,
):
    assert Settings(_env_file=None).google_backup_keep_count == 3
    test_settings.google_client_id = "test-client-id"
    test_settings.google_client_secret = "test-client-secret"
    test_settings.google_backup_keep_count = 2

    auth_url_res = client.post("/api/backup/google/auth-url", headers=auth_headers)
    assert auth_url_res.status_code == 200
    auth_url = auth_url_res.json()["auth_url"]
    parsed = urlparse(auth_url)
    qs = parse_qs(parsed.query)
    assert qs["client_id"] == ["test-client-id"]
    assert "select_account" in qs["prompt"][0]
    assert "state" in qs

    calls: list[dict] = []
    mock_http = httpx.Client(transport=_mock_google_transport(calls))

    refresh_token, email = exchange_code_for_tokens(
        code="auth-code-xyz",
        redirect_uri="http://localhost:8000/api/backup/google/callback",
        client_id=test_settings.google_client_id,
        client_secret=test_settings.google_client_secret,
        http_client=mock_http,
    )
    assert refresh_token == "mock-refresh-token"
    assert email == "client.selected@gmail.com"

    cfg = get_or_create_backup_config(db_session, test_settings)
    cfg.google_refresh_token = refresh_token
    cfg.google_email = email
    cfg.auto_backup_enabled = True
    cfg.backup_interval_hours = 6
    db_session.commit()

    # Client can list and create/select their own Google Drive folder
    folders = list_drive_folders(db_session, test_settings, http_client=mock_http)
    assert len(folders) == 2

    created_folder = create_drive_folder_and_select(
        db_session, test_settings, "Custom Client Folder", http_client=mock_http
    )
    assert created_folder["id"] == "folder_custom"
    assert created_folder["name"] == "Custom Client Folder"

    updated_cfg = run_google_drive_backup(
        db_session, test_settings, http_client=mock_http
    )
    assert updated_cfg.drive_folder_id == "folder_custom"
    assert updated_cfg.last_backup_status == "success"
    assert updated_cfg.last_backup_file == "riseon_backup_uploaded.db"
    assert any(
        c["method"] == "DELETE" and c["url"].endswith("/f_old") for c in calls
    )

    ran_soon = run_due_backup_if_needed(
        db_session, test_settings, http_client=mock_http
    )
    assert ran_soon is False

    updated_cfg.last_backup_at = datetime.now(timezone.utc) - timedelta(hours=7)
    db_session.commit()
    ran_due = run_due_backup_if_needed(
        db_session, test_settings, http_client=mock_http
    )
    assert ran_due is True

    disc = client.post("/api/backup/google/disconnect", headers=auth_headers)
    assert disc.status_code == 200
    assert disc.json()["connected"] is False


def test_booking_create_does_not_backup_and_daily_sync_handles_interval(
    client: TestClient,
    auth_headers: dict[str, str],
    db_session,
    test_settings: Settings,
    monkeypatch,
):
    test_settings.google_client_id = "test-client-id"
    test_settings.google_client_secret = "test-client-secret"

    cfg = get_or_create_backup_config(db_session, test_settings)
    cfg.google_refresh_token = "mock-refresh-token"
    cfg.google_email = "client.selected@gmail.com"
    cfg.drive_folder_id = "folder_custom"
    cfg.auto_backup_enabled = True
    cfg.backup_interval_hours = 24
    db_session.commit()

    calls: list[dict] = []
    orig_client = httpx.Client
    monkeypatch.setattr(
        "app.services.gdrive_backup.httpx.Client",
        lambda *args, **kwargs: orig_client(transport=_mock_google_transport(calls)),
    )

    res = client.post(
        "/api/bookings",
        json={
            "customer_name": "Auto Backup Customer",
            "phone": "9876543210",
            "event_date": "2026-12-29",
            "start_time": "18:00:00",
            "end_time": "22:00:00",
            "location": "Kochi",
            "services": "Foam + Sound",
            "total_amount": 25000,
            "status": "Confirmed",
            "advance_amount": 5000,
        },
        headers=auth_headers,
    )
    assert res.status_code == 201
    assert not any(
        "/upload/drive/v3/files" in c["url"] and c["method"] == "POST"
        for c in calls
    )

    sync1 = client.post("/api/backup/google/auto-sync", headers=auth_headers)
    assert sync1.status_code == 200
    assert sync1.json() == {"backed_up": True}
    assert any(
        "/upload/drive/v3/files" in c["url"] and c["method"] == "POST"
        for c in calls
    )

    calls.clear()
    sync2 = client.post("/api/backup/google/auto-sync", headers=auth_headers)
    assert sync2.status_code == 200
    assert sync2.json() == {"backed_up": False}
    assert calls == []

    db_session.expire_all()
    status_res = client.get("/api/backup/google/status", headers=auth_headers)
    assert status_res.status_code == 200
    assert status_res.json()["last_backup_status"] == "success"
    assert status_res.json()["last_backup_file"] == "riseon_backup_uploaded.db"
