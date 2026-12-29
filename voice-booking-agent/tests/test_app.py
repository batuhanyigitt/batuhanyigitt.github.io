import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bookingagent.app import WEB, agent_id, create_app
from bookingagent.engine import Engine
from bookingagent.salon import DEMO

VISIT = {
    "service": "saç kesimi",
    "staff": "Ayla",
    "start": "2026-12-30T10:00",
    "name": "Deniz",
    "phone": "555 010 199",
}


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    now = datetime(2026, 12, 29, 11, 0, tzinfo=UTC)
    return TestClient(create_app(Engine(DEMO, tmp_path / "t.db", now=lambda: now), "agent_x"))


def test_book_find_and_cancel(client: TestClient) -> None:
    slots = client.post(
        "/api/tools/find_slots", json={"service": "saç kesimi", "day": "2026-12-30"}
    ).json()["slots"]
    assert slots[0]["start"] == VISIT["start"]
    saved = client.post("/api/tools/book", json=VISIT).json()["booking"]
    assert "phone" not in saved
    found = client.post("/api/tools/find_bookings", json={"phone": "555010199"}).json()
    assert [item["id"] for item in found["bookings"]] == [saved["id"]]
    body = {"booking_id": saved["id"], "phone": "555010199"}
    assert client.post("/api/tools/cancel", json=body).json()["ok"]
    assert client.get("/api/day/2026-12-30").json()["bookings"] == []


def test_a_refusal_is_a_sentence_the_agent_can_say(client: TestClient) -> None:
    client.post("/api/tools/book", json=VISIT)
    reply = client.post("/api/tools/book", json={**VISIT, "phone": "555010200"})
    assert reply.status_code == 409
    assert "doldu" in reply.json()["message"]


def test_other_host_names_are_refused(client: TestClient) -> None:
    assert client.get("/api/salon", headers={"host": "evil.example"}).status_code == 400


def test_page_says_it_is_an_ai_and_its_files_exist(client: TestClient) -> None:
    page = client.get("/").text
    assert "yapay zekâ asistanı" in page
    for path in re.findall(r'(?:src|href)="(/web/[^"]+)"', page):
        assert client.get(path).status_code == 200
    script = (WEB / "app.js").read_text("utf-8")
    for name in set(re.findall(r'\$\("(\w+)"\)', script)):
        assert f'id="{name}"' in page


def test_agent_id_is_read_from_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ELEVENLABS_AGENT_ID", raising=False)
    (tmp_path / ".env").write_text("ELEVENLABS_AGENT_ID=agent_1\n")
    assert agent_id(tmp_path / ".env") == "agent_1"
    assert agent_id(tmp_path / "none") == ""


def test_agent_tools_match_the_page_and_the_salon() -> None:
    folder = Path(__file__).parents[1] / "agent"
    tools = json.loads((folder / "tools.json").read_text("utf-8"))
    script = (WEB / "app.js").read_text("utf-8")
    prompt = (folder / "prompt.md").read_text("utf-8")
    for tool in tools:
        assert f"async {tool['name']}(input)" in script
        for field, allowed in (("service", list(DEMO.services)), ("staff", DEMO.staff)):
            if field in tool["parameters"]:
                assert tool["parameters"][field]["enum"] == allowed
    for service in DEMO.services.values():
        assert f"{service.name} ({service.minutes} minutes, {service.price} zloti)" in prompt
