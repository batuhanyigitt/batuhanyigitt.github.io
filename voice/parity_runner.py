"""Runs a list of booking steps through the Python engine and prints the answers as JSON (for parity.test.mjs)."""

import json
import sys
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "voice-booking-agent" / "src"))

from bookingagent.engine import BookingError, Engine, as_dicts  # noqa: E402
from bookingagent.salon import DEMO  # noqa: E402

steps = json.load(sys.stdin)
now = datetime.fromisoformat(steps["now"]).replace(tzinfo=ZoneInfo("Europe/Warsaw"))
with TemporaryDirectory() as folder:
    engine = Engine(DEMO, Path(folder) / "bookings.db", now=lambda: now)
    calls = {"find_slots": engine.find_slots, "book": engine.book, "find_bookings": engine.find_bookings,
             "cancel": engine.cancel, "day_view": engine.day_view}
    answers = []
    for name, args in steps["steps"]:
        try:
            result = calls[name](*args)
            answers.append({"ok": as_dicts(result) if isinstance(result, list) else asdict(result)})
        except BookingError as error:
            answers.append({"error": str(error)})
print(json.dumps(answers, ensure_ascii=False))
