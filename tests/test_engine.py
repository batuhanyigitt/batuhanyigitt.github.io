from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pytest

from bookingagent.engine import BookingError, Engine, clean_phone
from bookingagent.salon import DEMO

NOW = datetime(2026, 12, 29, 11, 0, tzinfo=UTC)  # Tuesday, 12:00 in Warsaw
WED = "2026-12-30"


@pytest.fixture
def engine(tmp_path: Path) -> Engine:
    return Engine(DEMO, tmp_path / "test.db", now=lambda: NOW)


def book(engine: Engine, start: str, staff: str = "Ayla", phone: str = "555010199") -> int:
    return engine.book("saç kesimi", staff, start, "Deniz", phone).id


def test_free_day_starts_at_opening(engine: Engine) -> None:
    slots = engine.find_slots("saç kesimi", WED)
    assert (slots[0].time, slots[0].day) == ("10:00", "Çarşamba 30.12.2026")


def test_today_offers_only_the_future(engine: Engine) -> None:
    assert engine.find_slots("fön", "2026-12-29")[0].time == "12:00"


def test_a_booked_time_moves_to_the_other_person_and_then_disappears(engine: Engine) -> None:
    book(engine, f"{WED}T10:00")
    assert engine.find_slots("saç kesimi", WED)[0].staff == "Can"
    book(engine, f"{WED}T10:00", staff="Can")
    assert engine.find_slots("saç kesimi", WED)[0].time == "10:45"


@pytest.mark.parametrize("start", ["09:45", "10:15", "10:30"])
def test_overlapping_appointments_are_refused(engine: Engine, start: str) -> None:
    book(engine, f"{WED}T10:00")
    with pytest.raises(BookingError):
        book(engine, f"{WED}T{start}", phone="555010200")


def test_back_to_back_is_fine(engine: Engine) -> None:
    assert book(engine, f"{WED}T10:00") != book(engine, f"{WED}T10:45")


def test_twenty_callers_want_the_same_time_and_one_gets_it(engine: Engine) -> None:
    def attempt(n: int) -> bool:
        try:
            book(engine, f"{WED}T15:00", phone=f"5550102{n:02d}")
            return True
        except BookingError:
            return False

    with ThreadPoolExecutor(20) as pool:
        assert sum(pool.map(attempt, range(20))) == 1


def test_asking_twice_gives_the_same_booking(engine: Engine) -> None:
    assert book(engine, f"{WED}T10:00") == book(engine, f"{WED}T10:00", phone="+48 555 010 199")
    assert len(engine.day_view(WED)) == 1


@pytest.mark.parametrize(
    ("start", "reason"),
    [
        ("2026-12-28T10:00", "geçmişte"),
        ("2026-12-29T11:00", "geçti"),
        ("2027-01-03T10:00", "kapalı"),
        ("2027-01-01T10:00", "kapalı"),
        (f"{WED}T18:30", "verilmiyor"),
        (f"{WED}T10:07", "verilmiyor"),
        ("2027-06-01T10:00", "En fazla"),
        ("yarın", "anlayamadım"),
    ],
)
def test_impossible_times_are_refused_with_a_reason(
    engine: Engine, start: str, reason: str
) -> None:
    with pytest.raises(BookingError, match=reason):
        book(engine, start)


def test_unknown_service_or_person_lists_the_real_ones(engine: Engine) -> None:
    with pytest.raises(BookingError, match="saç boyama"):
        engine.find_slots("masaj", WED)
    with pytest.raises(BookingError, match="Ayla, Can"):
        engine.find_slots("fön", WED, staff="Mehmet")


def test_only_the_owner_of_the_number_can_cancel(engine: Engine) -> None:
    number = book(engine, f"{WED}T10:00")
    with pytest.raises(BookingError, match="bulamadım"):
        engine.cancel(number, "555999999")
    assert engine.cancel(number, "0048555010199").time == "10:00"
    assert engine.find_bookings("555010199") == []
    assert engine.find_slots("saç kesimi", WED)[0].staff == "Ayla"


def test_short_phone_numbers_are_refused() -> None:
    with pytest.raises(BookingError, match="Telefon"):
        clean_phone("12345")


def test_clock_change_keeps_local_time(tmp_path: Path) -> None:
    later = Engine(DEMO, tmp_path / "s.db", now=lambda: datetime(2027, 3, 20, tzinfo=UTC))
    before = later.book("fön", "Can", "2027-03-27T10:00", "A", "555010199")
    after = later.book("fön", "Can", "2027-03-30T10:00", "A", "555010199")
    assert (before.time, after.time) == ("10:00", "10:00")
