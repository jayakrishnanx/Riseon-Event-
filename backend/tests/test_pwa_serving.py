from fastapi.testclient import TestClient


def test_fastapi_serves_built_pwa_and_api(client: TestClient):
    root = client.get("/")
    assert root.status_code == 200
    assert "text/html" in root.headers["content-type"]

    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    manifest_data = manifest.json()
    assert manifest_data["short_name"] == "Riseon Diary"
    assert manifest_data["display"] == "standalone"

    sw = client.get("/sw.js")
    assert sw.status_code == 200

    icon = client.get("/icons/apple-touch-icon.png")
    assert icon.status_code == 200
    assert icon.headers["content-type"] == "image/png"

    spa_route = client.get("/bookings")
    assert spa_route.status_code == 200
    assert "text/html" in spa_route.headers["content-type"]

    docs = client.get("/docs")
    assert docs.status_code == 200
    assert "swagger" in docs.text.lower()

    api_missing = client.get("/api/nonexistent")
    assert api_missing.status_code == 404
