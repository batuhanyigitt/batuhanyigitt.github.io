"""The local web server: python -m bookingagent.app

It listens on this computer only. The page talks to the voice agent, and the agent's tools call
the routes below.
"""

import os
from dataclasses import asdict
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from bookingagent.engine import BookingError, Engine, as_dicts
from bookingagent.salon import DEMO

WEB = Path(__file__).parent / "web"
PORT = 8765


class SlotQuery(BaseModel):
    service: str
    day: str
    staff: str | None = None
    after: str | None = None


class BookRequest(BaseModel):
    service: str
    staff: str
    start: str
    name: str = Field(max_length=80)
    phone: str = Field(max_length=40)


class PhoneQuery(BaseModel):
    phone: str = Field(max_length=40)


class CancelRequest(PhoneQuery):
    booking_id: int


def agent_id(path: Path = Path(".env")) -> str:
    if value := os.environ.get("ELEVENLABS_AGENT_ID"):
        return value
    if path.exists():
        for line in path.read_text("utf-8").splitlines():
            if line.startswith("ELEVENLABS_AGENT_ID="):
                return line.split("=", 1)[1].strip()
    return ""


def create_app(engine: Engine, agent: str) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
    )

    @app.exception_handler(BookingError)
    async def refused(request: Request, error: BookingError) -> JSONResponse:
        return JSONResponse({"ok": False, "message": str(error)}, status_code=409)

    @app.get("/api/salon")
    def salon() -> dict[str, Any]:
        info = engine.salon
        return {
            "name": info.name,
            "agent_id": agent,
            "currency": info.currency,
            "services": [asdict(service) for service in info.services.values()],
            "staff": info.staff,
            "today": engine.now().astimezone(info.zone).date().isoformat(),
        }

    @app.get("/api/day/{day}")
    def day(day: str) -> dict[str, Any]:
        return {"ok": True, "bookings": as_dicts(engine.day_view(day))}

    @app.post("/api/tools/find_slots")
    def find_slots(query: SlotQuery) -> dict[str, Any]:
        slots = engine.find_slots(query.service, query.day, query.staff, query.after)
        message = "" if slots else "Bu gün için uygun boş saat yok, başka bir gün dene."
        return {"ok": True, "slots": as_dicts(slots), "message": message}

    @app.post("/api/tools/book")
    def book(query: BookRequest) -> dict[str, Any]:
        saved = engine.book(query.service, query.staff, query.start, query.name, query.phone)
        return {"ok": True, "booking": asdict(saved)}

    @app.post("/api/tools/find_bookings")
    def find_bookings(query: PhoneQuery) -> dict[str, Any]:
        return {"ok": True, "bookings": as_dicts(engine.find_bookings(query.phone))}

    @app.post("/api/tools/cancel")
    def cancel(query: CancelRequest) -> dict[str, Any]:
        return {"ok": True, "booking": asdict(engine.cancel(query.booking_id, query.phone))}

    @app.get("/")
    def page() -> FileResponse:
        return FileResponse(WEB / "index.html")

    app.mount("/web", StaticFiles(directory=WEB), name="web")
    return app


def main() -> None:
    app = create_app(Engine(DEMO, Path("data/bookings.db")), agent_id())
    print(f"\nOpen in the browser:  http://localhost:{PORT}\nStop with Ctrl+C.\n")
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
