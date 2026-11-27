import json
from types import SimpleNamespace

import httpx
import pytest

from app.agent import llm
from app.config import Settings


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        return None

    def json(self):
        return self.data


class FakeHttpClient:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.request = None

    def post(self, url, *, json, timeout):
        self.request = {"url": url, "json": json, "timeout": timeout}
        if self.error:
            raise self.error
        return self.response


def _provider(data, *, timeout=120):
    client = FakeHttpClient(FakeResponse(data))
    return llm.OllamaProvider("http://localhost:11434", "qwen2.5:1.5b", timeout, client), client


def test_ollama_plan_uses_json_mode_model_and_validates_intent():
    provider, client = _provider({"message": {"role": "assistant", "content": '{"intent":"policy"}'}})

    plan = provider.plan("What is your return policy?", [], None)

    assert plan == {"intent": "policy"}
    request = client.request
    assert request["url"] == "http://localhost:11434/api/chat"
    assert request["timeout"] == 120
    assert request["json"]["model"] == "qwen2.5:1.5b"
    assert request["json"]["stream"] is False
    assert request["json"]["format"] == "json"
    assert request["json"]["options"] == {"temperature": 0}
    assert request["json"]["messages"][1]["content"].endswith("What is your return policy?")


def test_ollama_policy_answer_includes_retrieved_context():
    chunk = {
        "source": "return_policy.md",
        "section_title": "electronics",
        "text": "Headphones may be returned within the stated return window.",
    }
    provider, client = _provider({
        "message": {"role": "assistant", "content": json.dumps({"answer": "Use the stated return window."})}
    })

    answer = provider.answer_policy("What is the return policy for headphones?", [chunk])

    assert answer == "Use the stated return window."
    payload = json.loads(client.request["json"]["messages"][1]["content"])
    assert payload["retrieved_policy_passages"] == [{
        "source": "return_policy.md",
        "section_title": "electronics",
        "text": chunk["text"],
    }]
    assert client.request["json"]["format"] == "json"


def test_ollama_complete_forwards_tool_schemas_and_preserves_tool_calls():
    tool_calls = [{
        "function": {
            "name": "get_order_details",
            "arguments": {"order_id": 1},
        },
    }]
    provider, client = _provider({
        "message": {"role": "assistant", "content": "", "tool_calls": tool_calls}
    })
    tools = [{"type": "function", "function": {"name": "get_order_details", "parameters": {"type": "object"}}}]

    response = provider.complete([{"role": "user", "content": "Check order 1"}], tools=tools)

    assert client.request["json"]["tools"] == tools
    assert response["message"]["tool_calls"] == tool_calls


@pytest.mark.parametrize(
    ("error", "log_message"),
    [
        (httpx.ReadTimeout("private timeout detail"), "Ollama request timed out"),
        (httpx.ConnectError("private connection detail"), "Ollama is unavailable"),
    ],
)
def test_ollama_transport_failures_are_safe_provider_errors(caplog, error, log_message):
    client = FakeHttpClient(error=error)
    provider = llm.OllamaProvider("http://localhost:11434", "qwen2.5:1.5b", 30, client)

    with pytest.raises(llm.ProviderError, match="temporarily unavailable"):
        provider.complete([{"role": "user", "content": "private customer message"}])

    assert log_message in caplog.text
    assert "private" not in caplog.text
    assert "private customer message" not in caplog.text


def test_ollama_model_not_found_is_reported_without_response_body(caplog):
    request = httpx.Request("POST", "http://localhost:11434/api/chat")
    response = httpx.Response(404, request=request)
    error = httpx.HTTPStatusError("private model response", request=request, response=response)
    client = FakeHttpClient(error=error)
    provider = llm.OllamaProvider("http://localhost:11434", "qwen2.5:1.5b", 30, client)

    with pytest.raises(llm.ProviderError, match="temporarily unavailable"):
        provider.complete([{"role": "user", "content": "question"}])

    assert "Ollama model or endpoint unavailable (HTTP 404)" in caplog.text
    assert "private model response" not in caplog.text


@pytest.mark.parametrize(
    "response",
    [
        FakeResponse([]),
        FakeResponse({"message": {"content": None}}),
        FakeResponse({"message": {"content": "not-json"}}),
        FakeResponse({"message": {"content": '{"intent":"refund","amount":50000}'}}),
    ],
)
def test_ollama_malformed_responses_fail_safely(response):
    client = FakeHttpClient(response=response)
    provider = llm.OllamaProvider("http://localhost:11434", "qwen2.5:1.5b", 30, client)

    with pytest.raises(llm.ProviderError, match="invalid response"):
        provider.plan("Refund order #1", [], None)


def test_ollama_is_selected_without_mistral_key(monkeypatch):
    configured = SimpleNamespace(
        ai_provider="ollama",
        ollama_base_url="http://localhost:11434",
        ollama_model="qwen2.5:1.5b",
        ollama_timeout_seconds=120,
        mistral_api_key=None,
    )
    monkeypatch.setattr(llm, "settings", configured)
    llm._ollama_provider.cache_clear()

    provider = llm.get_provider()

    assert isinstance(provider, llm.OllamaProvider)
    assert provider.model == "qwen2.5:1.5b"
    provider._client.close()
    llm._ollama_provider.cache_clear()


def test_ollama_settings_are_validated_without_an_api_key():
    settings = Settings(_env_file=None, ai_provider="ollama")

    assert settings.mistral_api_key is None
    assert settings.ollama_base_url == "http://localhost:11434"
    assert settings.ollama_model == "qwen2.5:1.5b"

