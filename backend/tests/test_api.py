import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
from fastapi.testclient import TestClient
from app.core.config import settings
from app.main import app


client = TestClient(app)


def test_health_endpoint():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_cors_preflight_for_configured_frontend_origin():
    origin = settings.frontend_url.split(",")[0].strip()
    response = client.options("/api/v1/logs", headers={
        "Origin": origin,
        "Access-Control-Request-Method": "GET",
    })
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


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


def test_remaining_authenticated_api_routes(monkeypatch, tmp_path):
    email = f"routes-{uuid4().hex}@example.com"
    other_email = f"other-{uuid4().hex}@example.com"

    def authenticated_headers(user_email):
        registration = client.post("/api/v1/auth/register", json={
            "name": "Route Test", "email": user_email, "password": "secure-password",
        })
        assert registration.status_code == 200
        login = client.post("/api/v1/auth/login", json={
            "email": user_email, "password": "secure-password",
        })
        assert login.status_code == 200
        return {"Authorization": f"Bearer {login.json()['access_token']}"}

    headers = authenticated_headers(email)
    other_headers = authenticated_headers(other_email)
    assert client.get("/api/v1/logs", headers={"Authorization": "Bearer invalid"}).status_code == 401
    expired_token = jwt.encode({
        "sub": "1",
        "exp": datetime.now(timezone.utc) - timedelta(seconds=1),
    }, settings.secret_key, algorithm="HS256")
    assert client.get(
        "/api/v1/logs", headers={"Authorization": f"Bearer {expired_token}"},
    ).status_code == 401
    assert client.post("/api/v1/auth/register", json={"email": "missing-password@example.com"}).status_code == 422
    assert client.post("/api/v1/auth/login", json={
        "email": email, "password": "incorrect-password",
    }).status_code == 401

    log_upload = client.post(
        "/api/v1/logs/upload",
        headers=headers,
        files={"file": ("routes.log", b"2026-12-20 ERROR route coverage\n", "text/plain")},
    )
    assert log_upload.status_code == 200
    log_id = log_upload.json()["id"]
    assert client.get(f"/api/v1/logs/{log_id}", headers=other_headers).status_code == 404
    assert client.post(
        "/api/v1/logs/upload", headers=headers,
        files={"file": ("unsupported.exe", b"not allowed", "application/octet-stream")},
    ).status_code == 400

    monkeypatch.setattr("app.main.KNOWLEDGE_DIR", tmp_path)
    monkeypatch.setattr("app.main.add_document", lambda *_args: 1)
    monkeypatch.setattr("app.main.delete_document", lambda *_args: None)
    search_result = [{"title": "Route guide", "text": "Useful troubleshooting context", "score": 1.0}]
    monkeypatch.setattr("app.main.search", lambda *_args, **_kwargs: search_result)
    knowledge = client.post(
        "/api/v1/knowledge/upload",
        headers=headers,
        data={"title": "Route guide"},
        files={"file": ("route-guide.md", b"Troubleshooting context", "text/markdown")},
    )
    assert knowledge.status_code == 200
    document_id = knowledge.json()["id"]
    assert client.post("/api/v1/knowledge/search", headers=headers, json={
        "query": "route coverage",
    }).json()["items"] == search_result
    assert client.post("/api/v1/knowledge/search", headers=headers, json={
        "query": "",
    }).status_code == 422
    assert client.delete(f"/api/v1/knowledge/{document_id}", headers=other_headers).status_code == 404
    assert client.delete(f"/api/v1/knowledge/{document_id}", headers=headers).json() == {"deleted": True}

    async def fake_analysis(_prompt):
        return {
            "problem_summary": "Route investigation",
            "category": "Application",
            "observed_evidence": ["ERROR route coverage"],
            "potential_root_causes": ["Test input"],
            "confidence": "Low",
            "recommendations": ["Review test output"],
            "relevant_log_references": [],
            "validation_steps": ["Repeat the request"],
            "further_information_required": [],
        }

    monkeypatch.setattr("app.main.generate_structured_analysis", fake_analysis)
    investigation = client.post(
        "/api/v1/assistant/investigate", headers=headers, json={"log_file_id": log_id},
    )
    assert investigation.status_code == 200
    assert investigation.json()["summary"] == "Route investigation"
    assert client.delete(f"/api/v1/logs/{log_id}", headers=headers).json() == {"deleted": True}
    assert client.get(f"/api/v1/logs/{log_id}", headers=headers).status_code == 404

    monkeypatch.setattr("app.main.validate_destination", lambda _url: None)
    endpoint = client.post("/api/v1/monitor/endpoints", headers=headers, json={
        "name": "Test endpoint", "url": "https://monitor.example.test/health", "method": "GET",
    })
    assert endpoint.status_code == 200
    endpoint_id = endpoint.json()["id"]
    assert client.get("/api/v1/monitor/endpoints", headers=headers).json()["items"][0]["id"] == endpoint_id

    class FakeResponse:
        status_code = 204
        text = ""

    class FakeAsyncClient:
        def __init__(self, *_args, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get(self, _url):
            return FakeResponse()

    monkeypatch.setattr("app.main.httpx.AsyncClient", FakeAsyncClient)
    checked = client.post(f"/api/v1/monitor/check/{endpoint_id}", headers=headers)
    assert checked.status_code == 200
    assert checked.json()["success"] is True
    history = client.get("/api/v1/monitor/history", headers=headers)
    assert history.status_code == 200
    assert history.json()["items"][0]["endpoint_id"] == endpoint_id

    incident = client.post("/api/v1/incidents", headers=headers, json={
        "title": "Route test incident", "description": "Verify incident retrieval",
    })
    assert incident.status_code == 200
    incident_id = incident.json()["id"]
    assert client.get(f"/api/v1/incidents/{incident_id}", headers=headers).status_code == 200
    assert client.get(f"/api/v1/incidents/{incident_id}", headers=other_headers).status_code == 404
    injection_search = client.get(
        "/api/v1/incidents", headers=headers, params={"search": "' OR 1=1 --"},
    )
    assert injection_search.status_code == 200
    assert injection_search.json()["items"] == []
    assert client.delete(f"/api/v1/incidents/{incident_id}", headers=headers).json() == {"deleted": True}
    assert client.get(f"/api/v1/incidents/{incident_id}", headers=headers).status_code == 404


def test_analysis_run_requires_positive_owned_log_id(monkeypatch):
    def authenticated_headers(email):
        registration = client.post("/api/v1/auth/register", json={
            "name": "Analysis Test", "email": email, "password": "secure-password",
        })
        assert registration.status_code == 200
        login = client.post("/api/v1/auth/login", json={
            "email": email, "password": "secure-password",
        })
        assert login.status_code == 200
        return {"Authorization": f"Bearer {login.json()['access_token']}"}

    owner_headers = authenticated_headers(f"analysis-owner-{uuid4().hex}@example.com")
    other_headers = authenticated_headers(f"analysis-other-{uuid4().hex}@example.com")

    def upload_log(headers, filename):
        response = client.post(
            "/api/v1/logs/upload",
            headers=headers,
            files={"file": (filename, b"2026-12-30 ERROR analysis request test\n", "text/plain")},
        )
        assert response.status_code == 200
        return response.json()["id"]

    owner_log_id = upload_log(owner_headers, "owner.log")
    other_log_id = upload_log(other_headers, "other.log")

    async def fake_analysis(_prompt):
        return {
            "problem_summary": "Analysis request test",
            "category": "Application",
            "observed_evidence": ["ERROR analysis request test"],
            "potential_root_causes": ["Test input"],
            "confidence": "Low",
            "recommendations": ["Review test output"],
            "relevant_log_references": [],
            "validation_steps": ["Repeat the request"],
            "further_information_required": [],
        }

    monkeypatch.setattr("app.main.generate_structured_analysis", fake_analysis)
    monkeypatch.setattr("app.main.search", lambda *_args, **_kwargs: [])

    request_schema = app.openapi()["components"]["schemas"]["AnalysisRequest"]
    assert request_schema["required"] == ["log_file_id"]
    assert request_schema["properties"]["log_file_id"]["minimum"] == 1
    assert "default" not in request_schema["properties"]["log_file_id"]

    assert client.post("/api/v1/analysis/run", json={
        "log_file_id": owner_log_id,
    }).status_code == 401
    assert client.post("/api/v1/analysis/run", headers=owner_headers, json={}).status_code == 422
    for invalid_id in (0, -1):
        assert client.post("/api/v1/analysis/run", headers=owner_headers, json={
            "log_file_id": invalid_id,
        }).status_code == 422
    assert client.post("/api/v1/analysis/run", headers=owner_headers, json={
        "log_file_id": 2_147_483_647,
    }).status_code == 404
    assert client.post("/api/v1/analysis/run", headers=owner_headers, json={
        "log_file_id": other_log_id,
    }).status_code == 404

    result = client.post("/api/v1/analysis/run", headers=owner_headers, json={
        "log_file_id": owner_log_id,
    })
    assert result.status_code == 200
    assert result.json()["log_file_id"] == owner_log_id
