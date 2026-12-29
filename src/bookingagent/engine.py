"""The booking rules. The voice model may ask, but only this code decides.

Every time is stored in UTC and shown in the salon's own time zone.
"""

import re
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from bookingagent.salon import Salon, Service

DAYS = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
SCHEMA = """
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY,
    service TEXT NOT NULL,
    staff TEXT NOT NULL,
    start_utc TEXT NOT NULL,
    end_utc TEXT NOT NULL,
    name TEXT NOT NULL,
    phone TEXT NOT NULL,
    cancelled INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS by_staff ON bookings (staff, start_utc) WHERE cancelled = 0;
"""


class BookingError(ValueError):
    """The request breaks a rule. The text is safe to read out to the caller."""


@dataclass(frozen=True)
class Slot:
    staff: str
    start: str  # local time, 2027-01-05T14:00
    day: str
    time: str


@dataclass(frozen=True)
class Booking:
    id: int
    service: str
    staff: str
    start: str
    end: str
    day: str
    time: str
    name: str


def clean_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    if not 9 <= len(digits) <= 15:
        raise BookingError("Telefon numarası eksik görünüyor, en az 9 rakam olmalı.")
    return digits[-9:]  # the same number with and without a country code must match


class Engine:
    def __init__(
        self, salon: Salon, path: Path | str, now: Callable[[], datetime] | None = None
    ) -> None:
        self.salon = salon
        self.path = path
        self.now = now or (lambda: datetime.now(UTC))
        if isinstance(path, Path):
            path.parent.mkdir(parents=True, exist_ok=True)
        with self._open() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            yield db
        finally:
            db.close()

    def _service(self, name: str) -> Service:
        wanted = name.strip().casefold()
        for service in self.salon.services.values():
            if service.name.casefold() == wanted:
                return service
        raise BookingError(f"Bu hizmet yok. Hizmetler: {', '.join(self.salon.services)}.")

    def _staff(self, name: str | None) -> list[str]:
        if not name or not name.strip():
            return self.salon.staff
        for person in self.salon.staff:
            if person.casefold() == name.strip().casefold():
                return [person]
        raise BookingError(f"Bu isimde çalışan yok. Çalışanlar: {', '.join(self.salon.staff)}.")

    def _day(self, text: str) -> date:
        try:
            day = date.fromisoformat(text)
        except ValueError:
            raise BookingError("Tarihi anlayamadım.") from None
        today = self.now().astimezone(self.salon.zone).date()
        if day < today:
            raise BookingError("Bu tarih geçmişte kaldı.")
        if day > today + timedelta(days=self.salon.days_ahead):
            raise BookingError(f"En fazla {self.salon.days_ahead} gün sonrasına randevu verilir.")
        return day

    def _opening(self, day: date) -> tuple[datetime, datetime]:
        hours = self.salon.hours.get(day.weekday())
        if hours is None or day in self.salon.closed:
            raise BookingError(f"{DAYS[day.weekday()]} {day:%d.%m.%Y} günü salon kapalı.")
        zone = self.salon.zone
        return datetime.combine(day, hours[0], zone), datetime.combine(day, hours[1], zone)

    @staticmethod
    def _busy(db: sqlite3.Connection, staff: str, start: datetime, end: datetime) -> bool:
        row = db.execute(
            "SELECT 1 FROM bookings WHERE cancelled = 0 AND staff = ?"
            " AND start_utc < ? AND end_utc > ? LIMIT 1",
            (staff, _utc(end), _utc(start)),
        ).fetchone()
        return row is not None

    def find_slots(
        self,
        service: str,
        day: str,
        staff: str | None = None,
        after: str | None = None,
        limit: int = 6,
    ) -> list[Slot]:
        """Free start times on one day, spread over the staff who can take them."""
        wanted, people, when = self._service(service), self._staff(staff), self._day(day)
        opens, closes = self._opening(when)
        length = timedelta(minutes=wanted.minutes)
        earliest = max(opens, self.now().astimezone(self.salon.zone))
        if after:
            try:
                earliest = max(
                    earliest, datetime.combine(when, time.fromisoformat(after), self.salon.zone)
                )
            except ValueError:
                raise BookingError("Saati anlayamadım.") from None
        slots: list[Slot] = []
        with self._open() as db:
            start = opens
            while start + length <= closes and len(slots) < limit:
                if start >= earliest:
                    for person in people:
                        if not self._busy(db, person, start, start + length):
                            slots.append(
                                Slot(
                                    person,
                                    f"{start:%Y-%m-%dT%H:%M}",
                                    _day_name(start),
                                    f"{start:%H:%M}",
                                )
                            )
                            break
                start += timedelta(minutes=self.salon.step_minutes)
        return slots

    @staticmethod
    def _slot(staff: str, start: datetime) -> Slot:
        return Slot(staff, f"{start:%Y-%m-%dT%H:%M}", _day_name(start), f"{start:%H:%M}")

    def book(self, service: str, staff: str, start: str, name: str, phone: str) -> Booking:
        """Save one appointment. Asking twice for the same one gives the same booking back."""
        wanted, people, number = self._service(service), self._staff(staff), clean_phone(phone)
        if not staff.strip():
            raise BookingError("Çalışan seçilmedi.")
        if not name.strip():
            raise BookingError("İsim gerekli.")
        try:
            begin = datetime.fromisoformat(start).replace(tzinfo=self.salon.zone)
        except ValueError:
            raise BookingError("Saati anlayamadım.") from None
        opens, closes = self._opening(self._day(begin.date().isoformat()))
        end = begin + timedelta(minutes=wanted.minutes)
        on_step = (begin - opens) % timedelta(minutes=self.salon.step_minutes) == timedelta(0)
        if begin < opens or end > closes or not on_step:
            raise BookingError("Bu saatte randevu verilmiyor, boş saatlere tekrar bak.")
        if begin <= self.now():
            raise BookingError("Bu saat geçti.")
        with self._open() as db:
            db.execute("BEGIN IMMEDIATE")  # nobody else can write between the check and the save
            try:
                same = db.execute(
                    "SELECT * FROM bookings WHERE cancelled = 0 AND staff = ? AND start_utc = ?"
                    " AND phone = ? AND service = ?",
                    (people[0], _utc(begin), number, wanted.name),
                ).fetchone()
                if same is None:
                    if self._busy(db, people[0], begin, end):
                        raise BookingError("Bu saat az önce doldu, başka bir saat seçelim.")
                    db.execute(
                        "INSERT INTO bookings (service, staff, start_utc, end_utc, name, phone)"
                        " VALUES (?, ?, ?, ?, ?, ?)",
                        (wanted.name, people[0], _utc(begin), _utc(end), name.strip()[:80], number),
                    )
                    same = db.execute(
                        "SELECT * FROM bookings WHERE id = last_insert_rowid()"
                    ).fetchone()
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return self._booking(same)

    def find_bookings(self, phone: str) -> list[Booking]:
        with self._open() as db:
            rows = db.execute(
                "SELECT * FROM bookings WHERE cancelled = 0 AND phone = ? AND start_utc > ?"
                " ORDER BY start_utc",
                (clean_phone(phone), _utc(self.now())),
            ).fetchall()
        return [self._booking(row) for row in rows]

    def cancel(self, booking_id: int, phone: str) -> Booking:
        """Cancel a future appointment. The phone number must belong to it."""
        with self._open() as db:
            row = db.execute(
                "UPDATE bookings SET cancelled = 1 WHERE id = ? AND phone = ? AND cancelled = 0"
                " AND start_utc > ? RETURNING *",
                (booking_id, clean_phone(phone), _utc(self.now())),
            ).fetchone()
        if row is None:
            raise BookingError("Bu numaraya ait böyle bir randevu bulamadım.")
        return self._booking(row)

    def day_view(self, day: str) -> list[Booking]:
        """All appointments of one day, for the salon's own screen."""
        try:
            when = date.fromisoformat(day)
        except ValueError:
            raise BookingError("Tarihi anlayamadım.") from None
        begin = datetime.combine(when, time(0), self.salon.zone)
        end = datetime.combine(when + timedelta(days=1), time(0), self.salon.zone)
        with self._open() as db:
            rows = db.execute(
                "SELECT * FROM bookings WHERE cancelled = 0 AND start_utc >= ? AND start_utc < ?"
                " ORDER BY start_utc, staff",
                (_utc(begin), _utc(end)),
            ).fetchall()
        return [self._booking(row) for row in rows]

    def _booking(self, row: sqlite3.Row) -> Booking:
        start = datetime.fromisoformat(row["start_utc"]).astimezone(self.salon.zone)
        end = datetime.fromisoformat(row["end_utc"]).astimezone(self.salon.zone)
        return Booking(
            id=row["id"],
            service=row["service"],
            staff=row["staff"],
            start=f"{start:%Y-%m-%dT%H:%M}",
            end=f"{end:%Y-%m-%dT%H:%M}",
            day=_day_name(start),
            time=f"{start:%H:%M}",
            name=row["name"],
        )


def _utc(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def _day_name(moment: datetime) -> str:
    return f"{DAYS[moment.weekday()]} {moment:%d.%m.%Y}"


def as_dicts(items: list[Slot] | list[Booking]) -> list[dict[str, object]]:
    return [asdict(item) for item in items]
