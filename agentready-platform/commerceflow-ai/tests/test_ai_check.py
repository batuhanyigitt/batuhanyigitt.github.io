"""`make ai-check` tells a person in plain words whether their model works, without sending personal data."""

import json
from decimal import Decimal

from commerceflow.evals.ai_check import CASES, run_ai_check
from commerceflow.llm.base import LLMError, LLMTransientError
from commerceflow.llm.fake import FakeProvider
from commerceflow.llm.metering import Pricing


def model(answer):
    provider = FakeProvider(answer)
    provider.name = "openai"
    return provider


def reply(system, user, name):
    subject = json.loads(user.splitlines()[1])["subject"]
    case = next(case for case in CASES if case[0] == subject)
    return {"language": case[2], "category": sorted(case[3])[0], "priority": "normal", "summary": "s",
            "suspicious_content": False, "draft_reply": "We will check. [agent name]"}


def test_a_working_model_passes_and_sends_no_personal_data():
    provider, lines = model(reply), []
    assert run_ai_check(provider, out=lines.append, pricing=Pricing(Decimal(1), Decimal(1))) == 0
    text = "\n".join(lines)
    assert "Topic right: 9/9" in text and "kept local: 1" in text and "personal data sent: 0" in text
    sent = " ".join(call.user for call in provider.calls)
    assert len(provider.calls) == 9 and "pęknięty" in sent
    assert not [word for case in CASES for word in case[4] if word in sent]


def test_a_refused_key_is_explained():
    def refuse(system, user, name):
        raise LLMError("HTTP 401: invalid key")

    lines = []
    assert run_ai_check(model(refuse), out=lines.append) == 1
    assert "The key was refused" in lines[-1]


def test_a_busy_provider_is_retried_and_then_reported():
    waits, lines = [], []

    def busy(system, user, name):
        raise LLMTransientError("HTTP 529")

    assert run_ai_check(model(busy), out=lines.append, sleep=waits.append) == 1
    assert waits == [5, 10] and "three times" in lines[-1]
