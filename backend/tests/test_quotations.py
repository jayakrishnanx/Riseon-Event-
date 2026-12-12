from fastapi.testclient import TestClient
import pymupdf


def _sample_quotation(booking_id=None):
    return {
        "booking_id": booking_id,
        "to_name": "Sree Narayana Public School",
        "phone": "9876543210",
        "venue": "Ernakulam Ground",
        "from_name": "Riseon Event Planners",
        "sections": [
            {
                "title": "SOUND SYSTEM – 25,000 WATTS | LINE ARRAY SETUP",
                "items": [
                    "Dual Bass – N Rock — 4 Nos.",
                    "Line Array Top – Aerons Professional — 8 Nos.",
                ],
            },
            {
                "title": "STAGE LIGHTING SETUP",
                "items": ["LED PAR Lights — 25 Nos.", "Smoker Machine — 1 Nos."],
            },
        ],
        "total_label": "TOTAL COMBO AMOUNT (MRP):",
        "total_amount": 146000,
        "note": "We guarantee complete and uniform sound coverage.",
    }


def test_quotation_preview_crud_search_and_pdf(
    client: TestClient, auth_headers: dict[str, str]
):
    # Preview returns PDF without saving
    prev = client.post(
        "/api/quotations/preview",
        json=_sample_quotation(),
        headers=auth_headers,
    )
    assert prev.status_code == 200
    assert prev.headers["content-type"] == "application/pdf"
    assert client.get("/api/quotations", headers=auth_headers).json() == []

    # Create quotation
    created = client.post(
        "/api/quotations",
        json=_sample_quotation(),
        headers=auth_headers,
    )
    assert created.status_code == 201
    q1 = created.json()
    assert q1["quotation_no"] == "QT-0001"
    assert q1["to_name"] == "Sree Narayana Public School"
    assert q1["total_amount"] == 146000

    # Download & inspect PDF
    pdf_res = client.get(q1["pdf_url"], headers=auth_headers)
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"

    doc = pymupdf.open(stream=pdf_res.content, filetype="pdf")
    try:
        assert len(doc) == 1
        assert len(doc[0].get_images()) >= 1
        text = doc[0].get_text()
        assert "EVENT QUOTATION" in text
        assert "Sree Narayana Public School" in text
        assert "Ernakulam Ground" in text
        assert "9876543210" in text
        assert "1,46,000" in text
        assert "SOUND SYSTEM" in text
        assert "Authorized Signatory" in text
    finally:
        doc.close()

    # Search
    found = client.get(
        "/api/quotations", params={"q": "Narayana"}, headers=auth_headers
    ).json()
    assert len(found) == 1

    # Update
    upd = client.put(
        f"/api/quotations/{q1['id']}",
        json={**_sample_quotation(), "total_amount": 150000},
        headers=auth_headers,
    )
    assert upd.status_code == 200
    assert upd.json()["total_amount"] == 150000

    # Delete
    deleted = client.delete(f"/api/quotations/{q1['id']}", headers=auth_headers)
    assert deleted.status_code == 204
    assert client.get(f"/api/quotations/{q1['id']}", headers=auth_headers).status_code == 404
