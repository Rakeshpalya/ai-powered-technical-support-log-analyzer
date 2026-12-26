from fastapi.testclient import TestClient
from app.main import app


client = TestClient(app)


def test_health_endpoint():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_registration_login_and_log_upload():
    email = "audit-test@example.com"
    registration = client.post("/api/v1/auth/register", json={
        "name": "Audit Test", "email": email, "password": "secure-password",
    })
    assert registration.status_code in (200, 409)
    login = client.post("/api/v1/auth/login", json={
        "email": email, "password": "secure-password",
    })
    assert login.status_code == 200
    token = login.json()["access_token"]
    response = client.post(
        "/api/v1/logs/upload",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("audit.log", b"2026-12-20 10:32:15 ERROR Database timeout\n", "text/plain")},
    )
    assert response.status_code == 200
    assert response.json()["statistics"]["error_count"] == 1
