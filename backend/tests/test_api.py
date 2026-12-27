import json
from uuid import uuid4

from fastapi.testclient import TestClient
from app.main import app


client = TestClient(app)


def test_health_endpoint():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_authenticated_log_analysis_dashboard_and_reports(monkeypatch, tmp_path):
    email = f"audit-{uuid4().hex}@example.com"
    registration = client.post("/api/v1/auth/register", json={
        "name": "Audit Test", "email": email, "password": "secure-password",
    })
    assert registration.status_code == 200
    login = client.post("/api/v1/auth/login", json={
        "email": email, "password": "secure-password",
    })
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/auth/me", headers=headers).json()["email"] == email
    assert client.get("/api/v1/logs").status_code == 401

    response = client.post(
        "/api/v1/logs/upload",
        headers=headers,
        files={"file": ("audit.log", (
            b"2026-12-20 10:31:00 WARNING Database response slow\n"
            b"2026-12-20 10:32:15 ERROR Database timeout API_KEY=api-secret-value "
            b"password=db-secret-value Authorization: Bearer bearer-secret-value "
            b"DATABASE_URL=postgresql://db-user:db-password@db.example/neondb\n"
            b"2026-12-20 10:33:20 CRITICAL Service unavailable\n"
        ), "text/plain")},
    )
    assert response.status_code == 200
    secret_values = (
        "api-secret-value",
        "db-secret-value",
        "bearer-secret-value",
        "db-user",
        "db-password",
    )
    for secret in secret_values:
        assert secret not in json.dumps(response.json())
    log_id = response.json()["id"]
    assert response.json()["statistics"]["error_count"] == 1
    assert client.get("/api/v1/logs", headers=headers).json()["items"][0]["entry_count"] == 3
    log_details = client.get(f"/api/v1/logs/{log_id}", headers=headers)
    assert log_details.status_code == 200
    for secret in secret_values:
        assert secret not in json.dumps(log_details.json())

    async def fake_analysis(_prompt):
        return {
            "problem_summary": "Database timeout observed",
            "category": "Database",
            "observed_evidence": ["ERROR API_KEY=api-secret-value"],
            "potential_root_causes": ["Connection issue"],
            "confidence": "Low",
            "recommendations": ["Check database connectivity"],
            "relevant_log_references": ["line 1"],
            "validation_steps": ["Check connection"],
            "further_information_required": [],
        }

    monkeypatch.setattr("app.main.generate_structured_analysis", fake_analysis)
    result = client.post("/api/v1/analysis/run", headers=headers, json={"log_file_id": log_id})
    assert result.status_code == 200
    for secret in secret_values:
        assert secret not in json.dumps(result.json())
    analysis_id = result.json()["id"]
    assert client.get("/api/v1/analysis", headers=headers).json()["total"] == 1
    analysis_detail = client.get(f"/api/v1/analysis/{analysis_id}", headers=headers)
    assert analysis_detail.status_code == 200
    for secret in secret_values:
        assert secret not in json.dumps(analysis_detail.json())
    dashboard = client.get("/api/v1/dashboard", headers=headers).json()
    assert dashboard["total_log_files"] == 1
    assert dashboard["total_log_entries"] == 3
    assert dashboard["total_errors"] == 1
    assert dashboard["total_warnings"] == 1
    assert dashboard["critical_log_entries"] == 1

    json_report = client.get(f"/api/v1/reports/{analysis_id}/json", headers=headers)
    assert json_report.status_code == 200
    assert json_report.json()["potential_root_causes"] == ["Connection issue"]
    for secret in secret_values:
        assert secret not in json.dumps(json_report.json())
    assert client.get(f"/api/v1/reports/{analysis_id}/pdf", headers=headers).headers["content-type"] == "application/pdf"
    assert "text/csv" in client.get(f"/api/v1/reports/{analysis_id}/csv", headers=headers).headers["content-type"]
    assert client.get(f"/api/v1/reports/{analysis_id}/json").status_code == 401

    incident = client.post("/api/v1/incidents", headers=headers, json={
        "title": "Database outage", "description": "Investigate connection timeout",
        "severity": "High", "status": "Open",
    })
    assert incident.status_code == 200
    incident_id = incident.json()["id"]
    assert client.get("/api/v1/incidents", headers=headers).json()["items"][0]["id"] == incident_id
    updated = client.put(f"/api/v1/incidents/{incident_id}", headers=headers, json={
        **incident.json(), "status": "Investigating",
    })
    assert updated.json()["status"] == "Investigating"

    monkeypatch.setattr("app.main.KNOWLEDGE_DIR", tmp_path)
    monkeypatch.setattr("app.main.add_document", lambda *_args: 1)
    knowledge = client.post(
        "/api/v1/knowledge/upload",
        headers=headers,
        data={"title": "Database guide"},
        files={"file": ("database.md", b"Database timeout troubleshooting", "text/markdown")},
    )
    assert knowledge.status_code == 200
    assert client.get("/api/v1/knowledge", headers=headers).json()["items"][0]["title"] == "Database guide"

    monkeypatch.setattr("app.main.search", lambda *_args, **_kwargs: [])
    assistant = client.post("/api/v1/assistant/chat", headers=headers, json={"question": "Why database timeout?"})
    assert assistant.status_code == 200
    assert assistant.json()["answer"]["category"] == "Database"
    for secret in secret_values:
        assert secret not in json.dumps(assistant.json())

    unsafe_monitor = client.post("/api/v1/monitor/endpoints", headers=headers, json={
        "name": "Local host", "url": "http://127.0.0.1:8000/health", "method": "GET",
    })
    assert unsafe_monitor.status_code == 400
