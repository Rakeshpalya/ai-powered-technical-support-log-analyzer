import asyncio
import json

import httpx
import pytest

from app.core.config import settings
from app.services.ai_service import generate_structured_analysis, redact_sensitive_text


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
    monkeypatch.setattr(settings, "groq_api_key", "")
    monkeypatch.setattr(settings, "gemini_api_key", "configured-for-test")
    monkeypatch.setattr(settings, "llm_provider", "gemini")

    async def unavailable(_prompt):
        raise httpx.ConnectError("provider unavailable")

    monkeypatch.setattr("app.services.ai_service._gemini", unavailable)
    result = asyncio.run(generate_structured_analysis("ERROR database timeout"))

    assert result["confidence"] == "Low"
    assert "AI providers unavailable" in result["problem_summary"]
    assert result["observed_evidence"]


def test_gemini_request_uses_supported_rest_schema_and_parses_response(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", "")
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
    monkeypatch.setattr(settings, "groq_api_key", "")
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


def test_groq_success_uses_configured_model_and_openai_compatible_api(monkeypatch):
    api_key = "groq-secret-for-test"
    monkeypatch.setattr(settings, "groq_api_key", api_key)
    monkeypatch.setattr(settings, "groq_model", "openai/gpt-oss-120b")
    monkeypatch.setattr(settings, "gemini_api_key", "gemini-secret-for-test")
    real_async_client = httpx.AsyncClient

    def handle_request(request):
        assert request.url == "https://api.groq.com/openai/v1/chat/completions"
        assert request.headers["Authorization"] == f"Bearer {api_key}"
        payload = json.loads(request.content)
        assert payload["model"] == "openai/gpt-oss-120b"
        assert payload["response_format"] == {"type": "json_object"}
        return httpx.Response(
            200,
            json={
                "choices": [{
                    "message": {"content": json.dumps(VALID_ANALYSIS)}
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
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    result = asyncio.run(generate_structured_analysis("ERROR database timeout"))

    assert result == VALID_ANALYSIS


@pytest.mark.parametrize(
    ("failure", "status_code"),
    [("authentication", 401), ("rate_limit", 429), ("timeout", None)],
)
def test_groq_failures_fall_back_to_gemini(
    monkeypatch, caplog, failure: str, status_code: int | None
):
    groq_secret = "groq-secret-for-test"
    bearer_token = "provider-token-for-test"
    monkeypatch.setattr(settings, "groq_api_key", groq_secret)
    monkeypatch.setattr(settings, "groq_model", "openai/gpt-oss-120b")
    monkeypatch.setattr(settings, "gemini_api_key", "gemini-secret-for-test")
    gemini_calls = []

    async def groq_failure(_prompt):
        if failure == "timeout":
            raise httpx.ReadTimeout("request timed out")
        request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        response = httpx.Response(
            status_code,
            json={
                "error": {
                    "message": (
                        f"Rejected API key {groq_secret}; "
                        f"Authorization: Bearer {bearer_token}"
                    )
                }
            },
            request=request,
        )
        raise httpx.HTTPStatusError("provider error", request=request, response=response)

    async def gemini_success(_prompt):
        gemini_calls.append(True)
        return json.dumps(VALID_ANALYSIS)

    monkeypatch.setattr("app.services.ai_service._groq", groq_failure)
    monkeypatch.setattr("app.services.ai_service._gemini", gemini_success)

    result = asyncio.run(generate_structured_analysis("ERROR database timeout"))

    assert result == VALID_ANALYSIS
    assert gemini_calls == [True]
    assert groq_secret not in caplog.text
    assert bearer_token not in caplog.text
    if status_code is not None:
        assert f"HTTP {status_code}" in caplog.text
    else:
        assert "ReadTimeout" in caplog.text


def test_both_providers_failing_uses_deterministic_analysis(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", "groq-secret-for-test")
    monkeypatch.setattr(settings, "gemini_api_key", "gemini-secret-for-test")

    async def unavailable(_prompt):
        raise httpx.ConnectError("provider unavailable")

    monkeypatch.setattr("app.services.ai_service._groq", unavailable)
    monkeypatch.setattr("app.services.ai_service._gemini", unavailable)

    result = asyncio.run(generate_structured_analysis(
        "2026-12-27T09:00:00 ERROR database timeout API_KEY=api-secret-value "
        "password=db-secret-value Authorization: Bearer bearer-secret-value "
        "DATABASE_URL=postgresql://db-user:db-password@db.example/app"
    ))

    assert result["confidence"] == "Low"
    assert "AI providers unavailable" in result["problem_summary"]
    assert result["observed_evidence"]
    serialized = json.dumps(result)
    for secret in (
        "api-secret-value",
        "db-secret-value",
        "bearer-secret-value",
        "db-user",
        "db-password",
    ):
        assert secret not in serialized
    assert "2026-12-27T09:00:00" in serialized
    assert "ERROR database timeout" in serialized


def test_redaction_masks_credentials_and_preserves_technical_context():
    log_line = (
        "2026-12-27T09:00:00 ERROR auth-service API_KEY=api-secret-value "
        "password='db secret value' Authorization: Bearer bearer-secret-value "
        "DATABASE_URL=postgresql://db-user:db-password@db.example:5432/app "
        "request_url=https://api.example/path?access_token=oauth-secret-value "
        "gsk_abcdefghijklmnopqrstuvwxyz0123456789 trace_id=trace-123"
    )

    redacted = redact_sensitive_text(log_line)

    for secret in (
        "api-secret-value",
        "db secret value",
        "bearer-secret-value",
        "db-user",
        "db-password",
        "oauth-secret-value",
        "gsk_abcdefghijklmnopqrstuvwxyz0123456789",
    ):
        assert secret not in redacted
    assert "API_KEY=[REDACTED]" in redacted
    assert "password=[REDACTED]" in redacted
    assert "Authorization: [REDACTED]" in redacted
    assert "postgresql://[REDACTED]@db.example:5432/app" in redacted
    assert "access_token=[REDACTED]" in redacted
    assert "2026-12-27T09:00:00 ERROR auth-service" in redacted
    assert "trace_id=trace-123" in redacted


def test_sensitive_log_values_are_redacted_before_provider_requests_and_responses(
    monkeypatch,
):
    secrets = (
        "api-secret-value",
        "db secret value",
        "bearer-secret-value",
        "db-user",
        "db-password",
    )
    groq_key = secrets[0]
    gemini_key = "gemini-provider-key"
    log_line = (
        "2026-12-27T09:00:00 ERROR auth-service API_KEY=api-secret-value "
        "password='db secret value' Authorization: Bearer bearer-secret-value "
        "DATABASE_URL=postgresql://db-user:db-password@db.example:5432/app "
        "trace_id=trace-123"
    )
    monkeypatch.setattr(settings, "groq_api_key", groq_key)
    monkeypatch.setattr(settings, "groq_model", "openai/gpt-oss-120b")
    monkeypatch.setattr(settings, "gemini_api_key", gemini_key)
    monkeypatch.setattr(settings, "gemini_model", "gemini-test-model")
    real_async_client = httpx.AsyncClient
    request_bodies = []

    def handle_request(request):
        body = json.loads(request.content)
        request_bodies.append(body)
        if request.url.host == "api.groq.com":
            assert request.headers["Authorization"] == f"Bearer {groq_key}"
            provider_text = "\n".join(message["content"] for message in body["messages"])
            for secret in secrets:
                assert secret not in provider_text
            return httpx.Response(
                429,
                json={"error": {"message": "rate limit"}},
                request=request,
            )

        assert request.url.host == "generativelanguage.googleapis.com"
        assert request.headers["x-goog-api-key"] == gemini_key
        provider_text = "\n".join(
            part["text"]
            for content in body["contents"]
            for part in content["parts"]
        )
        for secret in secrets:
            assert secret not in provider_text
        response_analysis = {
            **VALID_ANALYSIS,
            "observed_evidence": [log_line],
            "recommendations": [f"Do not repeat {secrets[0]}"],
        }
        response_text = json.dumps(response_analysis)
        return httpx.Response(
            200,
            json={
                "candidates": [{
                    "content": {"parts": [{"text": response_text}]}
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
    result = asyncio.run(generate_structured_analysis(log_line))

    assert len(request_bodies) == 2
    for body in request_bodies:
        serialized_body = json.dumps(body)
        for secret in secrets:
            assert secret not in serialized_body
    serialized_result = json.dumps(result)
    for secret in secrets:
        assert secret not in serialized_result
    assert "2026-12-27T09:00:00 ERROR auth-service" in serialized_result
    assert "trace_id=trace-123" in serialized_result


def test_malformed_groq_json_falls_back_to_gemini(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", "groq-secret-for-test")
    monkeypatch.setattr(settings, "gemini_api_key", "gemini-secret-for-test")
    gemini_calls = []

    async def malformed_groq(_prompt):
        return "not valid JSON"

    async def gemini_success(_prompt):
        gemini_calls.append(True)
        return json.dumps(VALID_ANALYSIS)

    monkeypatch.setattr("app.services.ai_service._groq", malformed_groq)
    monkeypatch.setattr("app.services.ai_service._gemini", gemini_success)

    result = asyncio.run(generate_structured_analysis("ERROR database timeout"))

    assert result == VALID_ANALYSIS
    assert gemini_calls == [True]
