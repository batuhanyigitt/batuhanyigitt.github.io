"""Optional policy lookup for the demo shop. Only vetted public instructions enter customer drafts."""

import logging
import re
from pathlib import Path
from urllib.parse import urlsplit

from commerceflow.http import HttpTransport, TransportError
from commerceflow.triage.service import Triage

POLICIES = {
    "return_request": ("oakline-returns-policy", "How do I return an item?",
                       "1. Tell us within 30 days: use the returns form at returns.oakline.example "
                       "or write to support@oakline.example with your order number.",
                       {"en": "You can start a return at", "tr": "İade başvurusu için",
                        "pl": "Formularz zwrotu znajdziesz na", "de": "Das Rückgabeformular finden Sie unter"}),
    "shipping_delay": ("oakline-shipping-policy", "What should I do if my parcel is late or missing?",
                       "If your tracking has not changed for 3 working days, or the parcel shows as delivered "
                       "but you do not have it, write to support@oakline.example with your order number. "
                       "We investigate with the carrier and send a replacement or a refund.",
                       {"en": "For parcel enquiries, email your order number to",
                        "tr": "Kargo sorgusu için sipariş numaranızla yazın",
                        "pl": "W sprawie przesyłki wyślij numer zamówienia na adres",
                        "de": "Bei Versandfragen senden Sie Ihre Bestellnummer an"}),
}


class KnowledgeCore:
    def __init__(self, http: HttpTransport, url: str, token: str = "", *, token_file: str = "") -> None:
        """A token file is read on every lookup, so a renewed token works without a restart."""
        parsed = urlsplit(url)
        # Plain HTTP only on this machine or to a single-label service name on a private container network.
        internal = parsed.hostname is not None and "." not in parsed.hostname and ":" not in parsed.hostname
        local = parsed.scheme == "http" and (parsed.hostname in ("localhost", "127.0.0.1", "::1") or internal)
        if (not parsed.hostname or parsed.username is not None or parsed.query or parsed.fragment
                or (parsed.scheme != "https" and not local) or not (token or token_file) or not token.isprintable()):
            raise ValueError("Invalid KnowledgeCore URL or credential")
        self.http = http
        self.url = url.rstrip("/") + "/ask"
        self.token = token
        self.token_file = Path(token_file) if token_file else None

    def _token(self) -> str:
        return self.token_file.read_text(encoding="utf-8").strip() if self.token_file else self.token

    def ground(self, triage: Triage) -> tuple[Triage, str | None]:
        policy = POLICIES.get(triage.category)
        if not policy or triage.suspicious_content or triage.language == "other":
            return triage, None
        doc, question, evidence, labels = policy
        try:
            response = self.http.request(
                "POST", self.url, headers={"Authorization": f"Bearer {self._token()}"},
                json={"question": question, "language": "en", "include_sources": True}, timeout=30,
            )
            if response.status != 200:
                logging.getLogger(__name__).warning("KnowledgeCore lookup failed status=%d", response.status)
                return triage, None
            data = response.json()
        except (TransportError, OSError, ValueError, RecursionError):
            logging.getLogger(__name__).warning("KnowledgeCore lookup unavailable")
            return triage, None
        if not isinstance(data, dict) or data.get("status") != "answered":
            return triage, None
        sources = data.get("sources")
        if not isinstance(sources, dict):
            return triage, None
        for key, text in sources.items():
            if not re.fullmatch(rf"{doc}#p[1-9]\d*-c[1-9]\d*", key) or not isinstance(text, str):
                continue
            if evidence not in text.splitlines():
                continue
            target = "returns.oakline.example" if triage.category == "return_request" else "support@oakline.example"
            if target in triage.draft_reply:
                return triage, None
            body, marker, end = triage.draft_reply.partition("[agent name]")
            draft = f"{body.rstrip()}\n\n{labels[triage.language]}: {target}"
            if marker:
                draft += f"\n\n{marker}{end}"
            if len(draft) <= 1500:
                return triage.model_copy(update={"draft_reply": draft}), key
        return triage, None
