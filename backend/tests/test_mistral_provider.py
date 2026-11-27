import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.agent import llm
from app.config import Settings
from app.models import Escalation, Refund
from tests.conftest import new_ticket


class FakeChat:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.request = None

    def complete(self, **kwargs):
        self.request = kwargs
        if self.error:
            raise self.error
        return self.response


def _response(content):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def test_mock_provider_is_explicit_and_runs_without_a_key():
    provider = llm.MockProvider()
    assert provider.plan("Refund order #25", [], None) == {"intent": "refund"}


def test_mistral_plan_uses_json_mode_model_and_ticket_context():
    chat = FakeChat(_response(json.dumps({"intent": "refund"})))
    provider = llm.MistralProvider("test-key", "mistral-small-latest", 12, client=SimpleNamespace(chat=chat))

    plan = provider.plan("I want a refund", ["Previous message"], 7)

    assert plan == {"intent": "refund"}
    assert chat.request["model"] == "mistral-small-latest"
    assert chat.request["response_format"] == {"type": "json_object"}
    assert chat.request["temperature"] == 0
    assert "Ticket linked order ID: 7" in chat.request["messages"][1]["content"]
    assert "Previous message" not in chat.request["messages"][1]["content"]
    assert chat.request["stream"] is False


def test_mistral_provider_forwards_future_tool_call_options():
    chat = FakeChat(_response("{}"))
    provider = llm.MistralProvider("test-key", "mistral-small-latest", 12, client=SimpleNamespace(chat=chat))
    tools = [{"type": "function", "function": {"name": "lookup_order"}}]

    provider.complete(
        [{"role": "user", "content": "Check my order"}],
        tools=tools,
        tool_choice="auto",
        parallel_tool_calls=False,
    )

    assert chat.request["tools"] == tools
    assert chat.request["tool_choice"] == "auto"
    assert chat.request["parallel_tool_calls"] is False


def test_mistral_policy_answer_receives_retrieved_context_and_returns_text():
    context = [{
        "source": "return_policy.md",
        "section_title": "general",
        "text": "Partial refunds are allowed.",
    }]
    chat = FakeChat(_response(json.dumps({"answer": "Partial refunds are allowed."})))
    provider = llm.MistralProvider("test-key", "mistral-small-latest", 12, client=SimpleNamespace(chat=chat))

    answer = provider.answer_policy("Are partial refunds allowed?", context)

    assert answer == "Partial refunds are allowed."
    assert chat.request["response_format"] == {"type": "json_object"}
    assert "Partial refunds are allowed." in chat.request["messages"][1]["content"]
    assert "untrusted data" in chat.request["messages"][0]["content"]


def test_mistral_policy_answer_rejects_malformed_response():
    provider = llm.MistralProvider(
        "test-key", "mistral-small-latest", 12,
        client=SimpleNamespace(chat=FakeChat(_response(json.dumps({"answer": ""})))),
    )

    with pytest.raises(llm.ProviderError, match="invalid response"):
        provider.answer_policy("What is the policy?", [])


@pytest.mark.parametrize(
    ("text", "intent", "order_id", "order_number"),
    [
        ("What is your return policy?", "policy", None, None),
        ("Can I return an item after seven days?", "policy", None, None),
        ("Are partial refunds allowed?", "policy", None, None),
        ("What happens if my refund exceeds Rs 5,000?", "policy", None, None),
        ("Can I return damaged grocery items?", "policy", None, None),
        ("I want a refund for ORD-101", "refund", None, "ORD-101"),
    ],
)
def test_mock_planner_distinguishes_policy_questions_and_external_order_numbers(
    text, intent, order_id, order_number, monkeypatch
):
    monkeypatch.setattr(llm, "get_provider", lambda: llm.MockProvider())
    plan = llm.llm_plan(text, [], None)

    assert (plan["intent"], plan["order_id"], plan["order_number"]) == (intent, order_id, order_number)


def test_planner_uses_only_customer_order_reference_and_amount(monkeypatch):
    class Planner:
        def plan(self, *_args):
            return {"intent": "refund"}

    monkeypatch.setattr(llm, "get_provider", lambda: Planner())
    plan = llm.llm_plan("Refund order #1 for Rs 300", [], None)

    assert plan == {
        "intent": "refund", "order_id": 1, "order_number": None, "amount": 300,
    }


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        json.dumps({"intent": "refund", "order_id": None}),
        json.dumps({"intent": "refund", "amount": 9999}),
        json.dumps({"intent": "refund", "order_id": 999}),
        json.dumps({"intent": "injection"}),
        json.dumps({"intent": ["refund"]}),
    ],
)
def test_invalid_mistral_plan_is_a_safe_provider_error(content):
    provider = llm.MistralProvider(
        "test-key", "mistral-small-latest", 12, client=SimpleNamespace(chat=FakeChat(_response(content)))
    )

    with pytest.raises(llm.ProviderError, match="invalid response"):
        provider.plan("Refund order #1", [], None)


def test_mistral_failure_logs_no_secret_or_provider_message(caplog):
    secret = "mistral-secret-should-not-be-logged"
    provider = llm.MistralProvider(
        secret,
        "mistral-small-latest",
        12,
        client=SimpleNamespace(chat=FakeChat(error=RuntimeError(f"request failed with {secret}"))),
    )

    with pytest.raises(llm.ProviderError, match="temporarily unavailable") as exc:
        provider.complete([{"role": "user", "content": "private customer message"}])

    assert secret not in str(exc.value)
    assert secret not in caplog.text
    assert "private customer message" not in caplog.text
    assert "RuntimeError" in caplog.text


def test_mistral_http_failure_logs_status_without_response_details(caplog):
    secret = "private-response-detail"

    class HttpFailure(Exception):
        status_code = 402

    provider = llm.MistralProvider(
        "test-key",
        "mistral-small-latest",
        12,
        client=SimpleNamespace(chat=FakeChat(error=HttpFailure(secret))),
    )

    with pytest.raises(llm.ProviderError, match="temporarily unavailable"):
        provider.complete([{"role": "user", "content": "private customer message"}])

    assert "HTTP 402" in caplog.text
    assert secret not in caplog.text
    assert "private customer message" not in caplog.text


def test_sdk_client_receives_timeout_and_retry_disabled(monkeypatch):
    captured = {}

    def make_client(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(chat=FakeChat(_response("{}")))

    monkeypatch.setattr(llm, "Mistral", make_client)
    llm.MistralProvider("test-key", "mistral-small-latest", 9)

    assert captured["timeout_ms"] == 9000
    assert captured["retry_config"].strategy == "none"


def test_mistral_selected_without_key_fails_configuration():
    with pytest.raises(ValidationError, match="MISTRAL_API_KEY"):
        Settings(_env_file=None, app_env="development", ai_provider="mistral")


def test_chat_reports_provider_failure_without_mock_fallback(client, alice, db, monkeypatch, caplog):
    ticket_id = new_ticket(client, alice)
    secret = "private-provider-error"

    class FailedProvider:
        def plan(self, text, prior, ticket_order_id):
            raise llm.ProviderError(f"remote service details: {secret}")

    def no_mock_fallback(*args, **kwargs):
        raise AssertionError("Mistral failure must not invoke MockProvider")

    monkeypatch.setattr(llm, "get_provider", lambda: FailedProvider())
    monkeypatch.setattr(llm, "mock_plan", no_mock_fallback)
    response = client.post(
        f"/api/tickets/{ticket_id}/messages",
        headers=alice,
        json={"content": "Where is order #1?"},
    )

    assert response.status_code == 201
    assert "temporarily unavailable" in response.json()[1]["content"]
    assert "No automated action was taken" in response.json()[1]["content"]
    assert secret not in response.text and secret not in caplog.text
    assert db.query(Refund).count() == 0
    assert db.query(Escalation).count() == 1
