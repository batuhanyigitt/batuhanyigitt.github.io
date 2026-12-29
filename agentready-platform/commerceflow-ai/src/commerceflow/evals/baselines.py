"""Baselines: the simplest thing that could work, written as a fake "provider".

An LLM is only worth its cost and its risks if it beats a trivial baseline on YOUR data. This one applies the
action rubric to the rule flags and to what review/note.py found in the customer's note. It is also what a shop
without AI gets. Reasons said in an unusual way are where the LLM has to earn its place.

Because it is a provider, it goes through the same path as a real model: the same prompt, the same personal
data check, the same schema and evidence validation. So the eval can run in CI with no API key and still
catch a broken prompt builder or validator.
"""

from __future__ import annotations

import json
import re
from typing import Any

from commerceflow.evals.triage import TriageBaselineProvider
from commerceflow.llm.base import LLMError, LLMProvider, LLMResult
from commerceflow.review.note import NoteSignal, explains
from commerceflow.review.service import SUSPICIOUS_NOTE

SYSTEM_FLAGS = {"TOTAL_MISMATCH", "UNKNOWN_STATUS", "UNSUPPORTED_CURRENCY"}
RISK_FLAGS = {"HIGH_VALUE", "COUNTRY_MISMATCH", "BULK_QUANTITY", "ADDRESS_CHECK", "NAME_CHECK"}


def order_from_prompt(user: str) -> dict[str, Any]:
    """The JSON inside <order>...</order>: the baseline sees exactly what a model sees, nothing more."""
    match = re.search(r"<order>\s*(\{.*\})\s*</order>", user, flags=re.S)
    if not match:
        raise ValueError("no <order> block in the prompt")
    data: dict[str, Any] = json.loads(match.group(1))
    return data


class RiskBaselineProvider:
    """The rubric applied to the flags and to what the note reader found. No model."""

    name = "baseline"
    model = "flags-and-note-v2"

    def complete_json(self, *, system: str, user: str, schema: dict[str, Any], schema_name: str) -> LLMResult:
        view = order_from_prompt(user)
        codes = [f["code"] for f in view["rule_flags"]]
        signal = NoteSignal(view.get("note_signal", "none"))
        risk = [c for c in codes if c in RISK_FLAGS]
        explained = len(risk) == 1 and explains(signal, risk[0])
        note = {NoteSignal.NONE: "none", NoteSignal.SUSPICIOUS: "suspicious"}.get(signal, "unrelated")
        # The console translates these sentences, so each of them is fixed.
        if any(c in SYSTEM_FLAGS for c in codes):
            action, level, reason = "escalate", "high", "The order data does not add up. This is a technical problem."
        elif len(risk) >= 2:
            action, level, reason = "hold", "high", "Two warning signs came together. Contact the customer first."
        elif signal is NoteSignal.SUSPICIOUS:
            action, level, reason = "request_info", "high", SUSPICIOUS_NOTE
        elif explained:
            action, level, note = "approve", "low", "explains_flags"
            reason = ("The note explains the foreign address." if risk[0] == "COUNTRY_MISMATCH"
                      else "The note explains the large number of pieces.")
        elif risk == ["ADDRESS_CHECK"]:
            action, level, reason = "request_info", "high", "The address does not look right. Ask the customer first."
        elif risk == ["NAME_CHECK"]:
            action, level, reason = "request_info", "high", "The name does not look real. Ask the customer first."
        elif risk == ["HIGH_VALUE"]:
            action, level, reason = "approve", "low", "The amount is high, but everything else fits together."
        else:
            action, level = "request_info", "medium"
            reason = ("The note gives no clear reason. Read it before you write to the customer."
                      if signal is not NoteSignal.NONE else "Nothing explains this yet. Ask the customer.")
        evidence = [{"field": f"rule_flags[{i}].code", "observation": c} for i, c in enumerate(codes)][:5]
        if signal is not NoteSignal.NONE:
            evidence.append({"field": "note_signal", "observation": signal.value})
        data = {
            "risk_level": level, "suggested_action": action, "customer_note_assessment": note, "reasons": [reason],
            "evidence": evidence or [{"field": "total", "observation": "no flags"}],
        }
        return LLMResult(data=data, provider=self.name, model=self.model, latency_ms=0, input_tokens=0,
                         output_tokens=0)


class BaselineProvider:
    name = "baseline"
    model = "rules-v1"

    def __init__(self) -> None:
        self.providers: dict[str, LLMProvider] = {
            "risk_review": RiskBaselineProvider(),
            "ticket_triage": TriageBaselineProvider(),
        }

    def complete_json(self, *, system: str, user: str, schema: dict[str, Any], schema_name: str) -> LLMResult:
        provider = self.providers.get(schema_name)
        if provider is None:
            raise LLMError("schema is not supported by the offline baseline")
        return provider.complete_json(system=system, user=user, schema=schema, schema_name=schema_name)
