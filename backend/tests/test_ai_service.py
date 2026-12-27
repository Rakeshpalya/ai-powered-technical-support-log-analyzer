import asyncio
import json
import httpx

from app.core.config import settings
from app.services.ai_service import generate_structured_analysis


VALID_ANALYSIS = {
    "problem_summary": "Database connection timed out",
    "category": "Database",
    "observed_evidence": ["Database timeout"],
    "potential_root_causes": ["Connection pool exhaustion"],
    "confidence": "Medium",
    "recommendations": ["Check pool usage"],
    "relevant_log_references": [],
    "validation_steps": ["Inspect database metrics"],
    "further_information_required": [],
}


def test_provider_connection_failure_uses_rule_based_analysis(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "configured-for-test")
    monkeypatch.setattr(settings, "llm_provider", "gemini")

    async def unavailable(_prompt):
        raise httpx.ConnectError("provider unavailable")

    monkeypatch.setattr("app.services.ai_service._gemini", unavailable)
    result = asyncio.run(generate_structured_analysis("ERROR database timeout"))

    assert result["confidence"] == "Low"
    assert "AI provider unavailable" in result["problem_summary"]
    assert result["observed_evidence"]


def test_gemini_request_uses_supported_rest_schema_and_parses_response(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "test-api-key")
    monkeypatch.setattr(settings, "gemini_model", "gemini-test-model")
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    real_async_client = httpx.AsyncClient

    def handle_request(request):
        assert request.url.path.endswith("/v1beta/models/gemini-test-model:generateContent")
        assert request.url.query == b""
        assert request.headers["x-goog-api-key"] == "test-api-key"
        payload = json.loads(request.content)
        assert "systemInstruction" in payload
        assert "system_instruction" not in payload
        assert payload["generationConfig"]["responseMimeType"] == "application/json"
        return httpx.Response(
            200,
            json={
                "candidates": [{
                    "content": {"parts": [{"text": json.dumps(VALID_ANALYSIS)}]}
                }]
            },
            request=request,
        )

    def client_factory(*args, **kwargs):
        return real_async_client(
            *args,
            transport=httpx.MockTransport(handle_request),
            **kwargs,
        )

    monkeypatch.setattr("app.services.ai_service.httpx.AsyncClient", client_factory)
    result = asyncio.run(generate_structured_analysis("ERROR database timeout"))

    assert result == VALID_ANALYSIS


def test_http_provider_error_logs_safe_status_message_and_model(monkeypatch, caplog):
    secret_key = "test-api-key-secret"
    secret_token = "test-bearer-token"
    monkeypatch.setattr(settings, "gemini_api_key", secret_key)
    monkeypatch.setattr(settings, "gemini_model", "gemini-test-model")
    monkeypatch.setattr(settings, "llm_provider", "gemini")

    async def rejected(_prompt):
        request = httpx.Request("POST", "https://generativelanguage.googleapis.com/")
        response = httpx.Response(
            403,
            json={
                "error": {
                    "message": (
                        f"Permission denied for key {secret_key}; "
                        f"Authorization: Bearer {secret_token}"
                    )
                }
            },
            request=request,
        )
        raise httpx.HTTPStatusError("request failed", request=request, response=response)

    monkeypatch.setattr("app.services.ai_service._gemini", rejected)
    result = asyncio.run(generate_structured_analysis("ERROR database timeout"))

    assert result["confidence"] == "Low"
    assert "HTTP 403" in caplog.text
    assert "gemini-test-model" in caplog.text
    assert "Permission denied" in caplog.text
    assert secret_key not in caplog.text
    assert secret_token not in caplog.text
