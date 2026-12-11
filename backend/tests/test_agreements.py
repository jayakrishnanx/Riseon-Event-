from fastapi.testclient import TestClient
import pymupdf

from app.services.number_to_words import (
    amount_to_indian_rupees_words,
    format_indian_currency,
)


def _create_booking(client: TestClient, auth_headers: dict[str, str]) -> dict:
    res = client.post(
        "/api/bookings",
        json={
            "customer_name": "Nithin Varghese",
            "phone": "9446514943",
            "event_date": "2026-12-30",
            "start_time": "18:00:00",
            "end_time": "22:00:00",
            "location": "Crowne Plaza, Kochi",
            "services": "8000W Foam Machine, 10000W Sound System",
            "total_amount": 20000,
            "status": "Confirmed",
            "advance_amount": 5000,
            "advance_method": "UPI",
        },
        headers=auth_headers,
    )
    assert res.status_code == 201
    return res.json()


def test_indian_rupees_words_and_formatting():
    assert amount_to_indian_rupees_words(20000) == "Rupees Twenty Thousand Only"
    assert amount_to_indian_rupees_words(120000) == "Rupees One Lakh Twenty Thousand Only"
    assert format_indian_currency(120000) == "1,20,000"
    assert format_indian_currency(20000) == "20,000"


def test_agreement_preview_save_versions_and_pdf_content(
    client: TestClient, auth_headers: dict[str, str]
):
    booking = _create_booking(client, auth_headers)
    bid = booking["id"]

    defaults = client.get(f"/api/bookings/{bid}/agreement/defaults", headers=auth_headers)
    assert defaults.status_code == 200
    assert defaults.json()["duration"] == "4 hours"
    assert len(defaults.json()["services_groups"]) == 1

    payload = {
        "services_groups": [
            {
                "title": "A. FOAM PARTY",
                "items": ["8000W Foam Machine – Heavy Thickness Foam"],
            },
            {
                "title": "B. SOUND SYSTEM – 10,000 WATTS",
                "items": [
                    "2 Dual Subwoofers",
                    "4 Line Array Tops",
                    "2 Cordless Microphones",
                ],
            },
        ],
        "duration": "2 hours",
        "payment_rows": [
            {"description": "Foam Machine & Sound System (including travel)", "amount": 17000},
            {"description": "Generator (20 kWh)", "amount": 3000},
        ],
        "client_provided_items": [
            "Water supply required for operating the foam machine.",
            "Diesel for the generator.",
        ],
        "travel_note": "Travel charges for the foam and sound services are included in the ₹17,000 package amount. Generator diesel is not included.",
    }

    # Preview does NOT save a version
    preview_res = client.post(
        f"/api/bookings/{bid}/agreement/preview", json=payload, headers=auth_headers
    )
    assert preview_res.status_code == 200
    assert preview_res.headers["content-type"] == "application/pdf"
    assert client.get(f"/api/bookings/{bid}/agreements", headers=auth_headers).json() == []

    # Save version 1
    save_v1 = client.post(
        f"/api/bookings/{bid}/agreement", json=payload, headers=auth_headers
    )
    assert save_v1.status_code == 201
    v1 = save_v1.json()
    assert v1["version"] == 1
    assert v1["form_data"]["total_amount"] == 20000
    assert v1["form_data"]["amount_in_words"] == "Rupees Twenty Thousand Only"

    pdf_res = client.get(v1["pdf_url"], headers=auth_headers)
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"

    pdf_doc = pymupdf.open(stream=pdf_res.content, filetype="pdf")
    try:
        assert len(pdf_doc) >= 2
        for page in pdf_doc:
            assert len(page.get_images()) >= 1

        text = "\n".join(page.get_text() for page in pdf_doc)
        assert "Nithin Varghese" in text
        assert "BK-0001" in text
        assert "Rupees Twenty Thousand Only" in text
        assert text.count("20,000") >= 3
        # Advance paid (5,000) and remaining balance (15,000) must appear in the PDF
        assert "Advance / Amount Paid" in text
        assert "5,000" in text
        assert "Remaining Balance to be Paid" in text
        assert "15,000" in text
        assert "Rupees Five Thousand Only" in text
        assert "Rupees Fifteen Thousand Only" in text
        assert "10:00 PM" in text
        assert "FOR RISEON EVENT PLANNERS" in text
        assert "CLIENT / EVENT ORGANIZER" in text
    finally:
        pdf_doc.close()

    # Save version 2 with ₹1,20,000 total
    payload_v2 = {
        **payload,
        "payment_rows": [
            {"description": "Full Event Production", "amount": 120000},
        ],
    }
    save_v2 = client.post(
        f"/api/bookings/{bid}/agreement", json=payload_v2, headers=auth_headers
    )
    assert save_v2.status_code == 201
    v2 = save_v2.json()
    assert v2["version"] == 2
    assert v2["form_data"]["total_amount"] == 120000
    assert v2["form_data"]["amount_in_words"] == "Rupees One Lakh Twenty Thousand Only"

    versions = client.get(f"/api/bookings/{bid}/agreements", headers=auth_headers).json()
    assert [v["version"] for v in versions] == [2, 1]


def test_agreement_pdf_without_advance_omits_advance_rows(
    client: TestClient, auth_headers: dict[str, str]
):
    booking = client.post(
        "/api/bookings",
        json={
            "customer_name": "Zero Advance Client",
            "phone": "9446514943",
            "event_date": "2026-12-31",
            "start_time": "18:00:00",
            "end_time": "21:00:00",
            "location": "Kochi",
            "services": "Sound System",
            "total_amount": 15000,
            "status": "Confirmed",
            "advance_amount": 0,
        },
        headers=auth_headers,
    ).json()

    preview = client.post(
        f"/api/bookings/{booking['id']}/agreement/preview",
        json={
            "services_groups": [{"title": "SOUND", "items": ["10,000W System"]}],
            "duration": "3 hours",
            "payment_rows": [{"description": "Sound System", "amount": 15000}],
            "client_provided_items": ["Power supply"],
        },
        headers=auth_headers,
    )
    assert preview.status_code == 200
    doc = pymupdf.open(stream=preview.content, filetype="pdf")
    try:
        text = "\n".join(p.get_text() for p in doc)
        assert "Advance / Amount Paid" not in text
        assert "Remaining Balance to be Paid" not in text
        assert "15,000" in text
    finally:
        doc.close()
