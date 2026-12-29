"""One daily public storefront comparison per store, for a single gateway process."""
import asyncio
import json
import logging
import os
import shutil
import time
from datetime import date, timedelta
from pathlib import Path

from agentready_cloud.client import read_public

from . import insights, readiness

ROOT = Path(os.getenv("AR_WATCH_DIR", ".platform/watch"))
QA = Path(os.getenv("AR_QA_DIR", ".platform/qa"))
LOG = logging.getLogger(__name__)


def load(path):
    if not path.is_file():
        return {}
    return json.loads(path.read_text())


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data))
    temp.replace(path)


def record_catalog(store_id: int, snapshot: insights.CatalogDay) -> bool:
    """Atomically publish a complete day. Identical retries are safe."""
    import fcntl

    directory = ROOT / "catalog" / str(store_id)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{snapshot.day.isoformat()}.json"
    with (directory / "write.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if path.exists():
            return insights.CatalogDay.model_validate(load(path)) == snapshot
        save(path, snapshot.model_dump(mode="json"))
        return True


def catalog_days(store_id: int, as_of: date, span: int = 31) -> list[insights.CatalogDay]:
    directory = ROOT / "catalog" / str(store_id)
    days = []
    for offset in range(span):
        day = as_of - timedelta(days=offset)
        path = directory / f"{day.isoformat()}.json"
        if path.exists():
            snapshot = insights.CatalogDay.model_validate(load(path))
            if snapshot.day != day:
                raise ValueError("Unexpected catalog date")
            days.append(snapshot)
    return days


def forget(store_id: int) -> None:
    """The files of a store that was deleted."""
    shutil.rmtree(ROOT / "catalog" / str(store_id), ignore_errors=True)
    (ROOT / f"{store_id}.json").unlink(missing_ok=True)


def schedule(current, source):
    watch = dict(current) if current.get("source") == source else {}
    watch.update(active=True, source=source, next=0, status="Queued", failures=0, revision=time.time_ns())
    return watch


async def refresh(path, reader=read_public):
    watch = load(path)
    if not watch.get("active") or watch["next"] > time.time():
        return
    source = watch["source"]
    try:
        async with asyncio.timeout(65):
            status, content = await reader(source)
            report = await readiness.prospect(source, content, reader) if status == "ok" else None
    except (TimeoutError, OSError):
        status, report = "network_error", None
    except (ValueError, AssertionError):
        status, report = "unreadable_html", None
    if load(path) != watch:
        return
    delay = 86400
    watch["last_attempt"] = int(time.time())
    if report:
        watch.update(failures=0, previous=watch.get("latest"), latest=report, status="ok")
    else:
        watch["status"] = "No readable evidence" if status == "ok" else status
        watch["failures"] = watch.get("failures", 0) + 1
        if status in {"timeout", "network_error", "http_502", "http_503", "http_504"}:
            delay = {1: 900, 2: 3600}.get(watch["failures"], 86400)
    watch["next"] = watch["last_attempt"] + delay
    save(path, watch)


async def scheduler():
    while True:
        for path in ROOT.glob("*.json"):
            try:
                await refresh(path)
            except Exception:
                LOG.exception("Storefront refresh failed", exc_info=False)
        await asyncio.sleep(30)
