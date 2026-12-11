from datetime import date, timedelta
from fastapi.testclient import TestClient


def test_dashboard_totals_and_upcoming_bookings(
    client: TestClient, auth_headers: dict[str, str]
):
    today = date.today()
    this_month_date = today.replace(day=min(today.day, 28)).isoformat()
    next_month = (today.replace(day=1) + timedelta(days=35)).isoformat()

    # 1. Confirmed booking this month: 20,000 total, 5,000 advance -> 15,000 balance
    client.post(
        "/api/bookings",
        json={
            "customer_name": "Arun",
            "phone": "9876543210",
            "event_date": this_month_date,
            "start_time": "18:00:00",
            "end_time": "22:00:00",
            "location": "Kochi",
            "services": "Foam + Sound",
            "total_amount": 20000,
            "status": "Confirmed",
            "advance_amount": 5000,
            "advance_method": "UPI",
        },
        headers=auth_headers,
    )

    # 2. Completed booking this month: 10,000 total, 10,000 paid -> 0 balance
    client.post(
        "/api/bookings",
        json={
            "customer_name": "Meera",
            "phone": "9123456789",
            "event_date": this_month_date,
            "start_time": "10:00:00",
            "end_time": "13:00:00",
            "location": "Ernakulam",
            "services": "DJ Lights",
            "total_amount": 10000,
            "status": "Completed",
            "advance_amount": 10000,
            "advance_method": "Cash",
        },
        headers=auth_headers,
    )

    # 3. Cancelled booking this month: excluded from totals
    client.post(
        "/api/bookings",
        json={
            "customer_name": "Cancelled Client",
            "phone": "9998887776",
            "event_date": this_month_date,
            "start_time": "14:00:00",
            "end_time": "16:00:00",
            "location": "Aluva",
            "services": "Sound",
            "total_amount": 50000,
            "status": "Cancelled",
            "advance_amount": 0,
        },
        headers=auth_headers,
    )

    # 4. Confirmed booking next month: 15,000 total, 0 paid
    client.post(
        "/api/bookings",
        json={
            "customer_name": "Future Client",
            "phone": "9887766554",
            "event_date": next_month,
            "start_time": "19:00:00",
            "end_time": "22:00:00",
            "location": "Kakkanad",
            "services": "Foam Party",
            "total_amount": 15000,
            "status": "Confirmed",
            "advance_amount": 0,
        },
        headers=auth_headers,
    )

    res = client.get("/api/dashboard", headers=auth_headers)
    assert res.status_code == 200
    d = res.json()

    assert d["month_bookings_count"] == 2
    assert d["month_cancelled_count"] == 1
    assert d["month_total_amount"] == 30000
    assert d["month_paid_amount"] == 15000
    assert d["month_balance"] == 15000

    assert d["overall_bookings_count"] == 3
    assert d["overall_total_amount"] == 45000
    assert d["overall_paid_amount"] == 15000
    assert d["overall_balance"] == 30000

    assert len(d["upcoming_bookings"]) == 2
    assert d["upcoming_bookings"][0]["customer_name"] == "Arun"
    assert d["upcoming_bookings"][1]["customer_name"] == "Future Client"
