import asyncio
import httpx

from app.core.config import settings
from app.services.ai_service import generate_structured_analysis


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
