"""The hosted model: what may leave, what may come back, and what happens when it does not work."""
from __future__ import annotations

import json
from unittest.mock import Mock

import pytest
from commerceflow.llm.base import LLMError, LLMTransientError
from commerceflow.llm.fake import FakeProvider
from commerceflow.llm.providers import AnthropicProvider, OpenAIProvider
from conftest import sign_in

from agentready_gateway import ai
from agentready_gateway.db import Platform


def assistant(*answers, limit=100):
    script = list(answers)
    platform = Mock(spec=Platform)
    platform.reserve_ai_call.return_value = True
    platform.has_plan.return_value = False
    return ai.Assistant(platform, FakeProvider(responder=lambda *_: script.pop(0)), monthly_calls=limit)


@pytest.mark.parametrize(("env", "expected"), [
    ({}, None), ({"LLM_PROVIDER": "baseline"}, None), ({"LLM_PROVIDER": "ollama", "LLM_MODEL": "x"}, None),
    ({"LLM_PROVIDER": "openai", "LLM_MODEL": "m"}, None),  # no key
    ({"LLM_PROVIDER": "openai", "LLM_MODEL": "m", "OPENAI_API_KEY": "k"}, OpenAIProvider),
    ({"LLM_PROVIDER": "anthropic", "LLM_MODEL": "m", "ANTHROPIC_API_KEY": "k"}, AnthropicProvider),
])
def test_ai_is_on_only_with_a_hosted_provider_and_its_key(env, expected):
    provider = ai.Assistant.from_env(Mock(spec=Platform), env).provider
    assert provider is None if expected is None else isinstance(provider, expected)


@pytest.mark.parametrize(("text", "wrong"), [
    ("Zysk 1 234,50 zł, czyli 12,3%.", None), ("Profit is 1,234.50 PLN, about 1235 PLN or 12%.", None),
    ("Two tips: 1. raise prices 2. wait", None), ("Profit is 1,234.60 PLN.", "1,234.60"), ("Up 15%.", "15"),
    ("KAWA-250 sells best", None), ("Około 1.235 zł", None),
])
def test_only_figures_from_the_data_are_accepted(text, wrong):
    source = json.dumps({"profit": "1234.50 PLN", "margin": 12.3, "product": "KAWA-250"})
    assert ai.unknown_number(text, source) == wrong


def test_a_wrong_figure_gets_one_more_try_and_is_never_shown():
    good = {"summary": "You earned 50.00 PLN.", "actions": ["Raise the price."]}
    bad = {"summary": "You earned 5000 PLN.", "actions": []}
    helper = assistant(bad, good)
    assert ai.explain(helper, 1, "explain_profit", {"profit": "50.00 PLN"}, "en") == good
    assert "5000" in helper.provider.calls[1].system
    with pytest.raises(ai.Unavailable) as error:
        ai.explain(assistant(bad, bad), 1, "explain_profit", {"profit": "50.00 PLN"}, "en")
    assert error.value.code == "ai_answer"


@pytest.mark.parametrize(("failure", "code"), [
    (LLMError("x", status=401), "ai_key"), (LLMError("x", status=402), "ai_credit"),
    (LLMError("x", status=404), "ai_model"), (LLMTransientError("x"), "ai_busy"),
])
def test_provider_errors_become_plain_messages(failure, code):
    helper = assistant(failure)
    with pytest.raises(ai.Unavailable) as error:
        ai.test_call(helper, 1)
    assert error.value.code == code
    helper.platform.add_ai_failure.assert_called_once_with(1, "test")


def test_no_call_without_a_provider_or_over_the_limit():
    with pytest.raises(ai.Unavailable, match="off"):
        ai.test_call(ai.Assistant(Mock(spec=Platform), None), 1)
    helper = assistant({"ok": True})
    helper.platform.reserve_ai_call.return_value = False
    with pytest.raises(ai.Unavailable, match="limit"):
        ai.test_call(helper, 1)
    assert not helper.provider.calls


RULES = "Zwrot do 14 dni od dostawy.\n\nDostawa kosztuje 14,99 zł."


def draft(**change):
    return {"language": "pl", "topic": "return", "urgent": False, "summary": "Klientka chce zwrotu.",
            "reply": "Dzień dobry, zwrot jest możliwy do 14 dni od dostawy. [name]", "sources": ["shop-rules#1"],
            "missing": "", **change}


def test_a_reply_hides_the_person_and_cites_a_rule():
    helper = assistant(draft())
    message = "Dzień dobry, nazywam się Anna Nowak, anna@example.com. Chcę zwrócić kubek."
    result = ai.draft_reply(helper, 1, message, "pl", lambda _: (ai.rules_passages(RULES), True))
    [call] = helper.provider.calls
    assert "Nowak" not in call.user and "anna@" not in call.user and "kubek" in call.user
    assert result["sources"] == {"shop-rules#1": "Zwrot do 14 dni od dostawy."}
    assert "Nowak" not in result["sent"]


@pytest.mark.parametrize("bad", [
    draft(reply="Zwrot do 30 dni."), draft(sources=["shop-rules#9"]), draft(topic="refund"), {"reply": "x"}])
def test_a_reply_with_an_invented_term_or_source_is_refused(bad):
    with pytest.raises(ai.Unavailable, match="answer"):
        ai.draft_reply(assistant(bad, bad), 1, "Chcę zwrócić kubek.", "pl",
                       lambda _: (ai.rules_passages(RULES), True))


def test_a_long_manual_in_another_language_gets_a_second_search():
    found = {"q1": ({"a": "Opening hours"}, False), "zwrot return": ({"b": "Return within 30 days"}, False)}
    helper = assistant({"answered": False, "claims": []}, {"words": ["zwrot", "return"]},
                       {"answered": True, "claims": [{"text": "Masz 30 dni.", "sources": ["b"]}]})
    result = ai.answer_question(helper, 1, "q1", "pl", found.__getitem__)
    assert result == {"status": "answered", "answer": "Masz 30 dni.", "sources": {"b": "Return within 30 days"},
                      "claims": [{"text": "Masz 30 dni.", "chunk_ids": ["b"]}]}


@pytest.mark.db
def test_knowledge_is_written_by_the_model_but_internal_documents_stay_here(make_client, world, modules):
    modules.passages = {"oakline-returns-policy#p1-c1": "How long\n\nWithin 30 days."}
    script = [{"answered": True, "claims": [{"text": "Masz 30 dni.", "sources": ["oakline-returns-policy#p1-c1"]}]},
              {"answered": False, "claims": []}, LLMTransientError("down")]
    client = make_client(provider=FakeProvider(responder=lambda *_: script.pop(0)))
    headers = sign_in(client, "owner@a.example")
    path, body = f"/stores/{world['oakline']}/knowledge/ask", {"question": "Ile mam dni?", "language": "pl"}
    written = client.post(path, headers=headers, json=body).json()
    assert written["written"] and written["answer"] == "Masz 30 dni." and written["clearance"] == "support_agent"
    assert modules.kc_claims()["role"] == "support_agent"  # what the model may see
    for _ in range(2):  # not in the shared documents, then an outage: quotes from everything the owner may read
        quoted = client.post(path, headers=headers, json=body).json()
        assert not quoted["written"] and quoted["answer"] == "Within 30 days."
        assert modules.kc_claims()["role"] == "staff"


@pytest.mark.db
def test_the_monthly_limit_counts_every_call_of_every_store(make_client, world, platform):
    client = make_client(provider=FakeProvider(responder=lambda *_: {"ok": True}), monthly_calls=2)
    headers = sign_in(client, "owner@a.example")
    paths = [f"/stores/{world[name]}/ai/test" for name in ("oakline", "bergwerk", "oakline")]
    assert [client.post(path, headers=headers).status_code for path in paths] == [200, 200, 429]
    status = client.get(f"/stores/{world['oakline']}/ai", headers=headers).json()
    assert (status["on"], status["used_calls"], status["monthly_calls"]) == (True, 2, 2)
    assert [(row["purpose"], row["calls"], row["failed"]) for row in status["usage"]] == [("test", 1, 0)]
    assert status["usage"][0]["input_tokens"] > 0
    operator = sign_in(client, "operator@a.example")
    assert client.get(f"/stores/{world['oakline']}/ai", headers=operator).status_code == 403
