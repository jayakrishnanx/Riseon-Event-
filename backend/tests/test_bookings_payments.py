from fastapi.testclient import TestClient


def _sample_booking(**overrides):
    data = {
        "customer_name": "Arun Kumar",
        "phone": "9876543210",
        "event_date": "2026-12-20",
        "start_time": "18:00:00",
        "end_time": "22:00:00",
        "location": "Bolgatty Palace, Kochi",
        "services": "8000W Foam Machine, 10000W Sound System, DJ",
        "total_amount": 20000,
        "status": "Confirmed",
        "light_sound_team_name": "Riseon Pro Audio",
        "dj_artist_name": "DJ Vikram",
        "workers_names": "Rahul, Manoj, Sreejith",
        "notes": "Outdoor lawn setup",
        "advance_amount": 5000,
        "advance_method": "UPI",
        "advance_paid_on": "2026-12-07",
        "advance_note": "Booking advance",
    }
    data.update(overrides)
    return data


def test_create_booking_with_advance_and_balance_calculation(
    client: TestClient, auth_headers: dict[str, str]
):
    res = client.post("/api/bookings", json=_sample_booking(), headers=auth_headers)
    assert res.status_code == 201
    body = res.json()
    assert body["booking_no"] == "BK-0001"
    assert body["total_amount"] == 20000
    assert body["paid_amount"] == 5000
    assert body["balance"] == 15000
    assert len(body["payments"]) == 1
    assert body["payments"][0]["amount"] == 5000
    assert body["payments"][0]["method"] == "UPI"

    details_res = client.get(f"/api/bookings/{body['id']}/details", headers=auth_headers)
    assert details_res.status_code == 200
    details = details_res.json()
    assert details["booking_no"] == "BK-0001"
    assert len(details["payments"]) == 1
    assert details["agreements"] == []

    res2 = client.post(
        "/api/bookings",
        json=_sample_booking(customer_name="Meera Nair", phone="9123456789", advance_amount=0),
        headers=auth_headers,
    )
    assert res2.status_code == 201
    b2 = res2.json()
    assert b2["booking_no"] == "BK-0002"
    assert b2["paid_amount"] == 0
    assert b2["balance"] == 20000
    assert b2["payments"] == []


def test_add_and_delete_payments_updates_balance(
    client: TestClient, auth_headers: dict[str, str]
):
    booking = client.post(
        "/api/bookings",
        json=_sample_booking(total_amount=25000, advance_amount=5000),
        headers=auth_headers,
    ).json()
    booking_id = booking["id"]

    p1 = client.post(
        f"/api/bookings/{booking_id}/payments",
        json={"amount": 10000, "method": "Bank", "paid_on": "2026-12-10", "note": "Part 2"},
        headers=auth_headers,
    )
    assert p1.status_code == 201
    p1_id = p1.json()["id"]

    p2 = client.post(
        f"/api/bookings/{booking_id}/payments",
        json={"amount": 10000, "method": "Cash", "paid_on": "2026-12-20", "note": "Final"},
        headers=auth_headers,
    )
    assert p2.status_code == 201

    detail = client.get(f"/api/bookings/{booking_id}", headers=auth_headers).json()
    assert detail["paid_amount"] == 25000
    assert detail["balance"] == 0

    del_res = client.delete(f"/api/payments/{p1_id}", headers=auth_headers)
    assert del_res.status_code == 204

    detail_after = client.get(f"/api/bookings/{booking_id}", headers=auth_headers).json()
    assert detail_after["paid_amount"] == 15000
    assert detail_after["balance"] == 10000


def test_search_and_filter_bookings(client: TestClient, auth_headers: dict[str, str]):
    client.post(
        "/api/bookings",
        json=_sample_booking(
            customer_name="Deepak Menon",
            phone="9988776655",
            event_date="2026-12-22",
            status="Confirmed",
        ),
        headers=auth_headers,
    )
    client.post(
        "/api/bookings",
        json=_sample_booking(
            customer_name="Sneha Joseph",
            phone="8877665544",
            event_date="2026-12-25",
            location="Marine Drive Convention",
            status="Completed",
        ),
        headers=auth_headers,
    )

    assert len(client.get("/api/bookings", params={"q": "deepak"}, headers=auth_headers).json()) == 1
    assert len(client.get("/api/bookings", params={"q": "8877665544"}, headers=auth_headers).json()) == 1
    assert len(client.get("/api/bookings", params={"q": "marine drive"}, headers=auth_headers).json()) == 1
    assert len(client.get("/api/bookings", params={"date": "2026-12-22"}, headers=auth_headers).json()) == 1
    completed = client.get("/api/bookings", params={"status": "Completed"}, headers=auth_headers).json()
    assert len(completed) == 1
    assert completed[0]["customer_name"] == "Sneha Joseph"


def test_update_delete_and_validation(client: TestClient, auth_headers: dict[str, str]):
    created = client.post("/api/bookings", json=_sample_booking(), headers=auth_headers).json()
    bid = created["id"]

    upd = client.put(
        f"/api/bookings/{bid}",
        json={"location": "Le Meridien Kochi", "status": "Completed", "total_amount": 22000},
        headers=auth_headers,
    )
    assert upd.status_code == 200
    assert upd.json()["balance"] == 17000

    # Edit advance amount up, down to 0, and reject > total_amount
    upd_adv = client.put(
        f"/api/bookings/{bid}",
        json={"advance_amount": 8000, "advance_method": "Bank"},
        headers=auth_headers,
    )
    assert upd_adv.status_code == 200
    assert upd_adv.json()["paid_amount"] == 8000
    assert upd_adv.json()["balance"] == 14000
    assert upd_adv.json()["payments"][0]["method"] == "Bank"

    upd_zero = client.put(
        f"/api/bookings/{bid}",
        json={"advance_amount": 0},
        headers=auth_headers,
    )
    assert upd_zero.status_code == 200
    assert upd_zero.json()["paid_amount"] == 0
    assert upd_zero.json()["balance"] == 22000
    assert upd_zero.json()["payments"] == []

    bad_adv = client.put(
        f"/api/bookings/{bid}",
        json={"advance_amount": 25000},
        headers=auth_headers,
    )
    assert bad_adv.status_code == 422

    assert client.post("/api/bookings", json=_sample_booking(phone="123"), headers=auth_headers).status_code == 422
    assert (
        client.post(
            "/api/bookings",
            json=_sample_booking(start_time="20:00:00", end_time="18:00:00"),
            headers=auth_headers,
        ).status_code
        == 422
    )
    assert client.post("/api/bookings", json=_sample_booking(total_amount=0), headers=auth_headers).status_code == 422

    assert client.delete(f"/api/bookings/{bid}", headers=auth_headers).status_code == 204
    assert client.get(f"/api/bookings/{bid}", headers=auth_headers).status_code == 404


def test_conflict_detection_with_exclude_id(client: TestClient, auth_headers: dict[str, str]):
    b1 = client.post(
        "/api/bookings",
        json=_sample_booking(
            customer_name="Existing Event",
            event_date="2026-12-28",
            start_time="17:00:00",
            end_time="21:00:00",
        ),
        headers=auth_headers,
    ).json()

    client.post(
        "/api/bookings",
        json=_sample_booking(
            customer_name="Cancelled Event",
            event_date="2026-12-28",
            start_time="17:00:00",
            end_time="21:00:00",
            status="Cancelled",
        ),
        headers=auth_headers,
    )

    overlap = client.get(
        "/api/bookings/conflicts",
        params={"date": "2026-12-28", "start": "19:00:00", "end": "23:00:00"},
        headers=auth_headers,
    ).json()
    assert overlap["has_conflict"] is True
    assert overlap["conflicts"][0]["id"] == b1["id"]

    adjacent = client.get(
        "/api/bookings/conflicts",
        params={"date": "2026-12-28", "start": "14:00:00", "end": "17:00:00"},
        headers=auth_headers,
    ).json()
    assert adjacent["has_conflict"] is False

    self_edit = client.get(
        "/api/bookings/conflicts",
        params={
            "date": "2026-12-28",
            "start": "17:00:00",
            "end": "21:00:00",
            "exclude_id": b1["id"],
        },
        headers=auth_headers,
    ).json()
    assert self_edit["has_conflict"] is False


def test_calendar_and_database_backup(client: TestClient, auth_headers: dict[str, str]):
    client.post(
        "/api/bookings",
        json=_sample_booking(customer_name="Event 1", event_date="2026-12-15"),
        headers=auth_headers,
    )
    client.post(
        "/api/bookings",
        json=_sample_booking(
            customer_name="Event 2",
            event_date="2026-12-15",
            start_time="10:00:00",
            end_time="13:00:00",
        ),
        headers=auth_headers,
    )

    cal = client.get("/api/calendar", params={"month": "2026-12"}, headers=auth_headers)
    assert cal.status_code == 200
    assert cal.json()["marked_dates"]["2026-12-15"]["count"] == 2
    assert len(cal.json()["bookings"]) == 2

    backup_res = client.get("/api/backup", headers=auth_headers)
    assert backup_res.status_code == 200
    assert backup_res.content.startswith(b"SQLite format 3\x00")


def test_whatsapp_auto_confirmation_on_booking_create(
    client: TestClient,
    auth_headers: dict[str, str],
    monkeypatch,
):
    from app.config import get_settings
    from app.services import whatsapp as wa_service

    # Without Cloud API credentials, booking still succeeds and reports not_configured
    res_unconfigured = client.post(
        "/api/bookings",
        json=_sample_booking(customer_name="No API Client", phone="9876543210"),
        headers=auth_headers,
    )
    assert res_unconfigured.status_code == 201
    assert res_unconfigured.json()["whatsapp_status"] == "not_configured"

    # With Cloud API credentials, POST /api/bookings automatically sends via Graph API
    settings = get_settings()
    monkeypatch.setattr(settings, "whatsapp_access_token", "test-wa-token")
    monkeypatch.setattr(settings, "whatsapp_phone_number_id", "1234567890")
    captured = {}

    class DummyResp:
        status_code = 200
        text = '{"messages":[{"id":"wamid.123"}]}'

    def fake_post(url, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers
        captured["json"] = json
        return DummyResp()

    monkeypatch.setattr(wa_service.httpx, "post", fake_post)

    res_sent = client.post(
        "/api/bookings",
        json=_sample_booking(
            customer_name="Auto WA Client",
            phone="09876543210",
            event_date="2026-12-20",
        ),
        headers=auth_headers,
    )
    assert res_sent.status_code == 201
    data = res_sent.json()
    assert data["whatsapp_status"] == "sent"
    assert "graph.facebook.com" in captured["url"]
    assert captured["json"]["to"] == "919876543210"
    assert "Auto WA Client" in captured["json"]["text"]["body"]

