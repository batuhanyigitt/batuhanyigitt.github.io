"""Owner-initiated, stateless basket previews and an optional private calculator."""
import asyncio
import hashlib
import hmac
import os
import threading
import time
from typing import Literal
from uuid import UUID

import httpx
from fastapi import FastAPI, Header
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import Field, ValidationError, field_validator

from .contribution import Money, Snapshot

FIELDS = ["store_id", "run_id", "currency", "rules", "discount_percent"]
TRANSFER_FIELDS = FIELDS + ["lines.quantity", "lines.amount"]


class Line(Snapshot):
    quantity: int = Field(ge=1, le=100000)
    amount: Money


class Basket(Snapshot):
    run_id: str
    currency: Literal["PLN"]
    rules: Literal["discount-v1"]
    lines: list[Line] = Field(min_length=1, max_length=100)
    discount_percent: int = Field(ge=0, le=100)

    @field_validator("run_id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        if str(UUID(value)) != value:
            raise ValueError("Expected canonical UUID")
        return value


class LocalLine(Line):
    name: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=254)


class Preview(Basket):
    lines: list[LocalLine] = Field(min_length=1, max_length=100)
    send_now: bool = False


class PrivateBasket(Basket):
    store_id: int = Field(gt=0, le=2**63 - 1)


class Summary(Snapshot):
    scenario_id: str
    subtotal: int
    discounted_subtotal: int
    recommendation: Literal["check_costs_before_launch", "review_zero_revenue"]
    unsupported: list[Literal["shipping", "costs", "returns"]] = Field(max_length=3)


class Conflict(Exception):
    pass


def calculate(body: PrivateBasket) -> Summary:
    subtotal = sum(line.amount for line in body.lines)
    discounted = (subtotal * (100 - body.discount_percent) + 50) // 100
    identity = hashlib.sha256(body.model_dump_json().encode()).hexdigest()
    return Summary(scenario_id=identity, subtotal=subtotal, discounted_subtotal=discounted,
                   recommendation="check_costs_before_launch" if discounted else "review_zero_revenue",
                   unsupported=["shipping", "costs", "returns"])


def permitted(store_id: int) -> bool:
    return str(store_id) in os.getenv("AR_SCENARIO_STORES", "").split(",")


async def preview(store_id: int, body: Preview) -> dict:
    # Construct a new wire object. Never serialize the caller's model or headers.
    wire = PrivateBasket(store_id=store_id, run_id=body.run_id, currency=body.currency, rules=body.rules,
                         discount_percent=body.discount_percent,
                         lines=[Line(quantity=line.quantity, amount=line.amount) for line in body.lines])
    local = calculate(wire)
    result = {**local.model_dump(), "mode": "local", "attempts": 0,
              "transfer_fields": TRANSFER_FIELDS}
    payload = wire.model_dump()
    if set(payload) != {*FIELDS, "lines"} or any(set(row) != {"quantity", "amount"} for row in payload["lines"]):
        return result
    key = os.getenv("AR_SCENARIO_KEY", "")
    if not body.send_now or not permitted(store_id) or len(key) < 32 or not key.isascii() or not key.isalnum():
        return result
    async with httpx.AsyncClient(trust_env=False, timeout=2, follow_redirects=False) as client:
        for attempt in (1, 2):
            if not permitted(store_id):
                break
            result["attempts"] = attempt
            try:
                async with asyncio.timeout(3):
                    response = await client.post("http://scenario-api:8010/v1/scenarios",
                                                 headers={"Authorization": f"Bearer {key}"}, json=payload)
                if response.status_code == 409:
                    raise Conflict
                if response.status_code in {502, 503, 504}:
                    continue
                if response.status_code == 200 and Summary.model_validate_json(response.content) == local:
                    result["mode"] = "private"
                break
            except (TimeoutError, httpx.TransportError):
                continue
            except ValidationError:
                break
    return result


def private_app() -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    lock = threading.Lock()
    jobs = {}

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"code": "invalid_scenario"}, status_code=422)

    @app.post("/v1/scenarios")
    def run(body: PrivateBasket, authorization: str = Header(default="")):
        key = os.getenv("AR_SCENARIO_KEY", "")
        if (len(key) < 32 or not key.isascii() or not key.isalnum() or not authorization.isascii()
                or not hmac.compare_digest(authorization, f"Bearer {key}") or not permitted(body.store_id)):
            return JSONResponse({"code": "denied"}, status_code=403)
        index = (body.store_id, body.run_id)
        digest = hashlib.sha256(body.model_dump_json().encode()).hexdigest()
        with lock:
            now = time.monotonic()
            while jobs and next(iter(jobs.values()))[0] <= now:
                jobs.pop(next(iter(jobs)))
            if index in jobs:
                summary = jobs[index][1]
                if digest != summary.scenario_id:
                    return JSONResponse({"code": "run_conflict"}, status_code=409)
                return summary
            if len(jobs) >= 4096:
                return JSONResponse({"code": "busy"}, status_code=503)
            summary = calculate(body)
            jobs[index] = (now + 3600, summary)
            return summary

    return app
