"""The fictional salon: what it offers, who works there and when it is open."""

from dataclasses import dataclass
from datetime import date, time
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Service:
    name: str
    minutes: int
    price: int


@dataclass(frozen=True)
class Salon:
    name: str
    zone: ZoneInfo
    currency: str
    services: dict[str, Service]
    staff: list[str]
    hours: dict[int, tuple[time, time]]  # weekday (Monday is 0) -> opening and closing time
    closed: frozenset[date] = frozenset()
    step_minutes: int = 15
    days_ahead: int = 60


WEEKDAY = (time(10), time(19))
DEMO = Salon(
    name="Örnek Kuaför",
    zone=ZoneInfo("Europe/Warsaw"),
    currency="PLN",
    services={
        service.name: service
        for service in (
            Service("saç kesimi", 45, 120),
            Service("sakal tıraşı", 30, 60),
            Service("saç boyama", 120, 320),
            Service("fön", 30, 80),
        )
    },
    staff=["Ayla", "Can"],
    hours={1: WEEKDAY, 2: WEEKDAY, 3: WEEKDAY, 4: WEEKDAY, 5: (time(9), time(16))},
    closed=frozenset({date(2027, 1, 1), date(2027, 1, 6)}),
)
