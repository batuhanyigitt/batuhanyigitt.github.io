"""The two adapters against scripted HTTP responses: request shape, parsing and error mapping."""

import random
from datetime import UTC, datetime

import pytest

from commerceflow.http import TransportTimeout
from commerceflow.jobs.retry import RetryPolicy
from commerceflow.jobs.worker import Worker
from commerceflow.llm.base import LLMError, LLMInvalidOutput, LLMRefusal, LLMTransientError
from commerceflow.llm.fake import FakeProvider
from commerceflow.llm.providers import AnthropicProvider, OpenAIProvider
from commerceflow.store.base import NewJob
from commerceflow.store.memory import InMemoryStore
from commerceflow.testing import ScriptedTransport, json_response

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["ok"],
          "properties": {"ok": {"type": "boolean"}}}


def call(provider):
    return provider.complete_json(system="sys", user="usr", schema=SCHEMA, schema_name="ping")


# --- OpenAI --------------------------------------------------------------------------------------

def openai_ok(content='{"ok": true}', finish_reason="stop", **message):
    return json_response({"model": "m-2026", "usage": {"prompt_tokens": 11, "completion_tokens": 3},
                          "choices": [{"finish_reason": finish_reason,
                                       "message": {"role": "assistant", "content": content, **message}}]})


def test_openai_request_shape_and_parsing():
    transport = ScriptedTransport(script=[openai_ok()])
    result = call(OpenAIProvider("sk-test", "m", transport))
    req = transport.requests[0]
    assert req.url == "https://api.openai.com/v1/chat/completions"
    assert req.headers["Authorization"] == "Bearer sk-test"
    assert req.json["response_format"]["json_schema"] == {"name": "ping", "schema": SCHEMA, "strict": True}
    assert not {"temperature", "reasoning_effort"} & set(req.json)          # only sent when configured
    assert req.json["store"] is False
    assert result.data == {"ok": True} and result.input_tokens == 11 and result.model == "m-2026"


def test_openai_refusal_truncation_and_invalid_json():
    with pytest.raises(LLMRefusal):
        call(OpenAIProvider("k", "m", ScriptedTransport(script=[openai_ok(content=None, refusal="I can't")])))
    with pytest.raises(LLMInvalidOutput, match="cut off"):
        call(OpenAIProvider("k", "m", ScriptedTransport(script=[openai_ok(content='{"ok": tr',
                                                                          finish_reason="length")])))
    with pytest.raises(LLMInvalidOutput):
        call(OpenAIProvider("k", "m", ScriptedTransport(script=[openai_ok(content="not json")])))


def test_other_providers_with_the_same_api_are_asked_in_the_way_they_support():
    no_schema = json_response({"error": {"message": "response_format json_schema is not supported"}}, status=400)
    fenced = openai_ok(content='Here you are:\n```json\n{"ok": true}\n```')
    transport = ScriptedTransport(script=[no_schema, no_schema, no_schema, fenced, fenced])
    provider = OpenAIProvider("AIza-key", "m", transport, base_url="https://llm.example.com/v1/", effort="low",
                              name="gemini", json_mode="auto")
    result = call(provider)
    assert result.data == {"ok": True} and result.provider == "gemini"
    strict, plain, free, text = (request.json for request in transport.requests)
    assert transport.requests[0].url == "https://llm.example.com/v1/chat/completions" and "store" not in strict
    assert strict["reasoning_effort"] == "low" and "reasoning_effort" not in plain
    assert strict["response_format"] == plain["response_format"] and free["response_format"] == {"type": "json_object"}
    assert "response_format" not in text and '"required": ["ok"]' in text["messages"][0]["content"]
    call(provider)  # it remembers, so the next answer costs one call
    assert len(transport.requests) == 5 and provider.json_mode == "text"


def test_a_wrong_key_is_not_asked_again_in_another_way():
    wrong = json_response({"error": {"code": 400, "message": "API key not valid. Please pass a valid API key."}},
                          status=400)
    transport = ScriptedTransport(script=[wrong])
    with pytest.raises(LLMError) as exc:
        call(OpenAIProvider("bad", "m", transport, base_url="https://llm.example.com/v1", json_mode="auto"))
    assert exc.value.status == 401 and len(transport.requests) == 1


def test_http_errors_are_classified():
    rate_limited = json_response({"error": "slow down"}, status=429, headers={"Retry-After": "4"})
    with pytest.raises(LLMTransientError) as exc:
        call(OpenAIProvider("k", "m", ScriptedTransport(script=[rate_limited])))
    assert exc.value.retry_after == 4.0
    with pytest.raises(LLMTransientError):
        call(OpenAIProvider("k", "m", ScriptedTransport(script=[TransportTimeout("read timeout")])))
    with pytest.raises(LLMError) as exc2:
        call(OpenAIProvider("bad", "m", ScriptedTransport(script=[json_response({"error": "x"}, status=401)])))
    assert not isinstance(exc2.value, LLMTransientError)  # a wrong key never fixes itself
    assert exc2.value.status == 401
    no_credit = json_response({"error": {"type": "insufficient_quota"}}, status=429)
    with pytest.raises(LLMError) as exc3:
        call(OpenAIProvider("k", "m", ScriptedTransport(script=[no_credit])))
    assert exc3.value.status == 402 and not isinstance(exc3.value, LLMTransientError)


def test_effort_is_sent_the_way_each_provider_names_it():
    openai, anthropic = ScriptedTransport(script=[openai_ok()]), ScriptedTransport(script=[anthropic_response()])
    call(OpenAIProvider("k", "m", openai, effort="low"))
    call(AnthropicProvider("k", "a", anthropic, effort="low"))
    assert openai.requests[0].json["reasoning_effort"] == "low"
    assert anthropic.requests[0].json["output_config"]["effort"] == "low"
    assert anthropic.requests[0].json["max_tokens"] >= 4000  # room for thinking and the answer


# --- Anthropic -----------------------------------------------------------------------------------

def anthropic_response(text='{"ok": true}', stop_reason="end_turn"):
    return json_response({"model": "a-1", "stop_reason": stop_reason,
                          "usage": {"input_tokens": 20, "output_tokens": 5},
                          "content": [{"type": "text", "text": text}]})


def test_anthropic_uses_native_json_outputs():
    transport = ScriptedTransport(script=[anthropic_response()])
    result = call(AnthropicProvider("key", "a", transport))
    req = transport.requests[0]
    assert req.url == "https://api.anthropic.com/v1/messages"
    assert req.headers["x-api-key"] == "key" and req.headers["anthropic-version"] == "2026-10-21"
    assert req.json["output_config"] == {"format": {"type": "json_schema", "schema": SCHEMA}}
    assert req.json["system"] == "sys" and "tools" not in req.json
    assert result.data == {"ok": True} and result.output_tokens == 5


def test_anthropic_refusal_truncation_and_overload():
    with pytest.raises(LLMRefusal):
        call(AnthropicProvider("k", "a", ScriptedTransport(script=[anthropic_response("", "refusal")])))
    with pytest.raises(LLMInvalidOutput, match="max_tokens"):
        call(AnthropicProvider("k", "a", ScriptedTransport(script=[anthropic_response('{"ok"', "max_tokens")])))
    with pytest.raises(LLMTransientError):
        call(AnthropicProvider("k", "a", ScriptedTransport(script=[json_response({}, status=529)])))
    with pytest.raises(LLMTransientError):  # a valid request: sending it again can work
        failed = anthropic_response("", "schema_enforcement_failed")
        call(AnthropicProvider("k", "a", ScriptedTransport(script=[failed])))


def test_anthropic_thinking_comes_before_the_text():
    reply = json_response({"stop_reason": "end_turn", "content": [
        {"type": "thinking", "thinking": "", "signature": "x"}, {"type": "text", "text": '{"ok": true}'}]})
    assert call(AnthropicProvider("k", "a", ScriptedTransport(script=[reply]))).data == {"ok": True}


# --- the worker already knows what to do with these errors ------------------------------------

def test_worker_honours_an_llm_rate_limit():
    store = InMemoryStore()
    now = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
    store.enqueue_job(NewJob("ask_llm", {}), run_after=now)
    llm = FakeProvider(responder=lambda *_: LLMTransientError("HTTP 429", retry_after=30))

    def ask_llm(_payload):
        llm.complete_json(system="s", user="u", schema=SCHEMA, schema_name="ping")

    worker = Worker(store, {"ask_llm": ask_llm}, policy=RetryPolicy(), worker_id="w",
                    clock=lambda: now, rng=random.Random(0))
    outcome = worker.run_once()
    assert (outcome.outcome, outcome.retry_in_s) == ("retry", 30)  # the provider's Retry-After, not a guess
