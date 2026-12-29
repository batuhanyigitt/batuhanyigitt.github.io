"""Settings from environment variables. Secrets never have defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from .mail import Mailer


@dataclass(frozen=True)
class CommerceFlowInstance:
    url: str
    dashboard_key: str = field(repr=False)


@dataclass(frozen=True)
class Settings:
    database_url: str = field(repr=False)
    knowledgecore_url: str = ""
    knowledgecore_jwt_secret: str = field(default="", repr=False)
    # Name -> deployment. A store points at one name; one name serves at most one store.
    commerceflow: dict[str, CommerceFlowInstance] = field(default_factory=dict)
    session_hours: int = 12
    upstream_timeout_s: float = 10.0
    knowledge_timeout_s: float = 120.0
    mailer: Mailer = field(default_factory=Mailer)
    signup: bool = False
    sales_email: str = ""

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Settings:
        source = dict(os.environ) if env is None else env
        instances = {}
        if source.get("COMMERCEFLOW_API_URL") and source.get("COMMERCEFLOW_DASHBOARD_KEY"):
            instances["default"] = CommerceFlowInstance(
                source["COMMERCEFLOW_API_URL"].rstrip("/"), source["COMMERCEFLOW_DASHBOARD_KEY"]
            )
        pilot_keys = [source.get(f"COMMERCEFLOW_PILOT_{suffix}_KEY", "") for suffix in ("A", "B")]
        if any(pilot_keys):
            if instances or len(set(pilot_keys)) != 2 or any(len(key.strip()) < 32 for key in pilot_keys):
                raise RuntimeError("Pilot mode requires two distinct keys and no default CommerceFlow")
            for suffix, key in zip(("a", "b"), pilot_keys, strict=True):
                instances[f"pilot-{suffix}"] = CommerceFlowInstance(f"http://pilot-{suffix}-api:8001", key)
        secret = source.get("KC_JWT_SECRET", "")
        if secret and len(secret.encode()) < 32:
            raise RuntimeError("KC_JWT_SECRET must contain at least 32 bytes")
        hours = int(source.get("GATEWAY_SESSION_HOURS") or 12)
        if not 1 <= hours <= 72:
            raise RuntimeError("GATEWAY_SESSION_HOURS must be between 1 and 72")
        return cls(
            database_url=source.get("GATEWAY_DATABASE_URL", ""),
            knowledgecore_url=source.get("KNOWLEDGECORE_API_URL", "").rstrip("/"),
            knowledgecore_jwt_secret=secret,
            commerceflow=instances,
            session_hours=hours,
            mailer=Mailer(host=source.get("SMTP_HOST", ""), port=int(source.get("SMTP_PORT") or 587),
                          user=source.get("SMTP_USER", ""), password=source.get("SMTP_PASSWORD", ""),
                          sender=source.get("MAIL_FROM", ""),
                          public_url=source.get("CONSOLE_PUBLIC_URL", "").rstrip("/")),
            signup=source.get("SIGN_UP", "").lower() in ("on", "true", "1", "yes"),
            sales_email=source.get("SALES_EMAIL", "") or source.get("MAIL_FROM", ""),
        )

    def require_database(self) -> str:
        if not self.database_url:
            raise RuntimeError("missing required setting: GATEWAY_DATABASE_URL")
        return self.database_url
