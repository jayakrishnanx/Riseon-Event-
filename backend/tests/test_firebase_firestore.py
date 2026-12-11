import base64
import io
import json
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
import httpx
from openpyxl import load_workbook

from app.auth import hash_password
from app.config import Settings, get_settings
from app.database import get_db
from app.main import app
from app.services.firestore_client import _TOKEN_CACHE, _decode_value, _encode_value
from app.services.storage import FirestoreStore


def _generate_rsa_private_key_pem() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")


def _make_mock_firestore_and_drive_transport(store_docs: dict[str, dict[str, dict]], drive_calls: list[str]):
    counters: dict[str, int] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)

        # Google OAuth2 token endpoint (Service Account JWT + Drive refresh)
        if "oauth2.googleapis.com/token" in url:
            body_text = request.content.decode("utf-8")
            if "jwt-bearer" in body_text:
                return httpx.Response(200, json={"access_token": "fs_access_token", "expires_in": 3600})
            drive_calls.append(f"TOKEN {url}")
            return httpx.Response(200, json={"access_token": "drive_access_token", "expires_in": 3600})

        # Google Drive endpoints
        if "googleapis.com/drive/v3/files/" in url or "googleapis.com/upload/drive/v3/files" in url or url.endswith("/drive/v3/files") or "/drive/v3/files?" in url:
            drive_calls.append(f"{request.method} {url}")
            if "/upload/drive/v3/files" in url:
                return httpx.Response(200, json={"id": "drv_file_1", "name": "riseon_backup_firebase.json"})
            if "/drive/v3/files/folder_fb" in url:
                return httpx.Response(200, json={"id": "folder_fb", "name": "Firebase Backups", "trashed": False})
            return httpx.Response(200, json={"files": []})

        # Firestore :commit (atomic sequence counters)
        if "firestore.googleapis.com" in url and url.endswith(":commit"):
            payload = json.loads(request.content.decode("utf-8"))
            write_results = []
            for write in payload.get("writes", []):
                doc_path = write["transform"]["document"]
                counter_name = doc_path.rsplit("/", 1)[-1]
                counters[counter_name] = counters.get(counter_name, 0) + 1
                write_results.append(
                    {"transformResults": [{"integerValue": str(counters[counter_name])}]}
                )
            return httpx.Response(200, json={"writeResults": write_results})

        # Firestore document CRUD
        if "firestore.googleapis.com/v1/" in url and "/documents" in url:
            after_docs = request.url.path.split("/documents", 1)[1].lstrip("/")
            parts = [p for p in after_docs.split("/") if p]
            if len(parts) == 1:
                col = parts[0]
                docs_map = store_docs.get(col, {})
                docs_list = [
                    {"name": f"projects/p/databases/(default)/documents/{col}/{doc_id}", "fields": fields}
                    for doc_id, fields in docs_map.items()
                ]
                return httpx.Response(200, json={"documents": docs_list})

            if len(parts) == 2:
                col, doc_id = parts
                if request.method == "GET":
                    fields = store_docs.get(col, {}).get(doc_id)
                    if fields is None:
                        return httpx.Response(404, json={"error": {"status": "NOT_FOUND"}})
                    return httpx.Response(
                        200,
                        json={
                            "name": f"projects/p/databases/(default)/documents/{col}/{doc_id}",
                            "fields": fields,
                        },
                    )
                if request.method == "PATCH":
                    body = json.loads(request.content.decode("utf-8"))
                    fields = body.get("fields", {})
                    store_docs.setdefault(col, {})[doc_id] = fields
                    return httpx.Response(
                        200,
                        json={
                            "name": f"projects/p/databases/(default)/documents/{col}/{doc_id}",
                            "fields": fields,
                        },
                    )
                if request.method == "DELETE":
                    existed = store_docs.get(col, {}).pop(doc_id, None)
                    if existed is None:
                        return httpx.Response(404, json={"error": {"status": "NOT_FOUND"}})
                    return httpx.Response(200, json={})

        return httpx.Response(404, json={"error": f"Unhandled {request.method} {url}"})

    return httpx.MockTransport(handler)


def test_firebase_settings_parsing_raw_and_base64():
    pem = _generate_rsa_private_key_pem()
    sa_obj = {
        "project_id": "riseon-test-proj",
        "client_email": "firebase-adminsdk@riseon-test-proj.iam.gserviceaccount.com",
        "private_key": pem,
    }
    raw_cfg = Settings(_env_file=None, firebase_service_account_json=json.dumps(sa_obj))
    assert raw_cfg.firebase_enabled is True
    assert raw_cfg.firebase_credentials["project_id"] == "riseon-test-proj"

    b64_str = base64.b64encode(json.dumps(sa_obj).encode("utf-8")).decode("utf-8")
    b64_cfg = Settings(_env_file=None, firebase_service_account_json=b64_str)
    assert b64_cfg.firebase_enabled is True
    assert b64_cfg.firebase_credentials["client_email"] == sa_obj["client_email"]


def test_firestore_value_roundtrip():
    sample = {"flag": True, "count": 42, "amount": 1250.5, "tags": ["a", "b"], "empty": None, "nested": {"k": "v"}}
    encoded = _encode_value(sample)
    assert _decode_value(encoded) == sample


def test_full_end_to_end_firebase_firestore_api_and_drive_backup(
    tmp_path: Path, monkeypatch
):
    _TOKEN_CACHE.clear()
    pem = _generate_rsa_private_key_pem()
    sa_obj = {
        "project_id": "riseon-live-db",
        "client_email": "bot@riseon-live-db.iam.gserviceaccount.com",
        "private_key": pem,
    }
    agreements_dir = tmp_path / "agreements"
    agreements_dir.mkdir(parents=True, exist_ok=True)

    fb_settings = Settings(
        _env_file=None,
        owner_username="owner",
        owner_password="fb-strong-password",
        jwt_secret="firebase-test-jwt-secret-key-at-least-32-chars",
        agreements_dir=str(agreements_dir),
        firebase_service_account_json=json.dumps(sa_obj),
        google_client_id="cid",
        google_client_secret="csec",
    )

    store_docs: dict[str, dict[str, dict]] = {}
    drive_calls: list[str] = []
    transport = _make_mock_firestore_and_drive_transport(store_docs, drive_calls)
    orig_client = httpx.Client

    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setattr(
        "app.services.firestore_client.httpx.Client",
        lambda *args, **kwargs: orig_client(transport=transport),
    )
    monkeypatch.setattr(
        "app.services.gdrive_backup.httpx.Client",
        lambda *args, **kwargs: orig_client(transport=transport),
    )

    # Seed owner and connected Google Drive config in Firestore
    fs_store = FirestoreStore(fb_settings)
    fs_store.ensure_owner("owner", lambda: hash_password("fb-strong-password"))
    fs_store.update_backup_config(
        fb_settings,
        {
            "google_refresh_token": "fb_drive_refresh",
            "google_email": "client@gmail.com",
            "drive_folder_id": "folder_fb",
            "auto_backup_enabled": True,
        },
    )

    app.dependency_overrides[get_settings] = lambda: fb_settings
    app.dependency_overrides[get_db] = lambda: None
    try:
        with TestClient(app) as client:
            # 1. Auth login
            login = client.post(
                "/api/auth/login",
                json={"username": "owner", "password": "fb-strong-password"},
            )
            assert login.status_code == 200
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

            # 2. Create booking with advance (fast, no blocking Drive upload)
            b_res = client.post(
                "/api/bookings",
                json={
                    "customer_name": "Firebase Wedding",
                    "phone": "9876543210",
                    "event_date": "2026-12-25",
                    "start_time": "18:00:00",
                    "end_time": "22:00:00",
                    "location": "Kochi",
                    "services": "Foam + Sound + DJ",
                    "total_amount": 40000,
                    "status": "Confirmed",
                    "advance_amount": 10000,
                },
                headers=headers,
            )
            assert b_res.status_code == 201
            booking = b_res.json()
            assert booking["booking_no"] == "BK-0001"
            assert booking["paid_amount"] == 10000.0
            assert booking["balance"] == 30000.0
            assert not any("/upload/drive/v3/files" in c for c in drive_calls)

            # Daily auto-sync uploads once and skips repeat runs within interval
            daily_sync = client.post("/api/backup/google/auto-sync", headers=headers)
            assert daily_sync.status_code == 200
            assert daily_sync.json() == {"backed_up": True}
            assert any("/upload/drive/v3/files" in c for c in drive_calls)

            # 3. Dashboard & Calendar read from Firestore
            dash = client.get("/api/dashboard", headers=headers)
            assert dash.status_code == 200
            assert dash.json()["overall_bookings_count"] == 1
            assert dash.json()["overall_balance"] == 30000.0

            cal = client.get("/api/calendar?month=2026-12", headers=headers)
            assert cal.status_code == 200
            assert "2026-12-25" in cal.json()["marked_dates"]

            # 4. Agreement save & ephemeral PDF rebuild
            agr = client.post(
                f"/api/bookings/{booking['id']}/agreement",
                json={
                    "services_groups": [{"title": "SOUND", "items": ["Line Array"]}],
                    "duration": "4 hours",
                    "payment_rows": [{"description": "Full Event", "amount": 40000}],
                    "client_provided_items": ["Power"],
                    "travel_note": "Included",
                },
                headers=headers,
            )
            assert agr.status_code == 201
            agr_id = agr.json()["id"]
            for pdf in agreements_dir.rglob("*.pdf"):
                pdf.unlink()
            agr_pdf = client.get(f"/api/agreements/{agr_id}/pdf", headers=headers)
            assert agr_pdf.status_code == 200
            assert agr_pdf.content.startswith(b"%PDF")

            # 5. Quotation create, update, PDF rebuild
            q_res = client.post(
                "/api/quotations",
                json={
                    "booking_id": booking["id"],
                    "to_name": "Sree Narayana School",
                    "from_name": "Riseon Event Planners",
                    "sections": [{"title": "SOUND", "items": ["Dual Bass - 4 Nos."]}],
                    "total_label": "TOTAL COMBO AMOUNT (MRP):",
                    "total_amount": 146000,
                    "note": "Clear audio guaranteed.",
                },
                headers=headers,
            )
            assert q_res.status_code == 201
            assert q_res.json()["quotation_no"] == "QT-0001"
            q_id = q_res.json()["id"]

            # 6. Manual Excel (.xlsx) backup export from Firestore
            snap_res = client.get("/api/backup", headers=headers)
            assert snap_res.status_code == 200
            wb = load_workbook(io.BytesIO(snap_res.content))
            assert wb.sheetnames == ["Bookings", "Payments", "Quotations", "Agreements"]
            assert wb["Bookings"]["A2"].value == "BK-0001"
            assert wb["Payments"]["D2"].value == 10000.0
            assert wb["Quotations"]["A2"].value == "QT-0001"
            assert wb["Agreements"]["A2"].value == "BK-0001"

            # 7. Delete booking -> cascades payments & agreements, unlinks quotation
            del_res = client.delete(f"/api/bookings/{booking['id']}", headers=headers)
            assert del_res.status_code == 204
            assert len(store_docs.get("bookings", {})) == 0
            assert len(store_docs.get("payments", {})) == 0
            assert len(store_docs.get("agreements", {})) == 0
            q_after = client.get(f"/api/quotations/{q_id}", headers=headers)
            assert q_after.status_code == 200
            assert q_after.json()["booking_id"] is None
    finally:
        app.dependency_overrides.clear()
