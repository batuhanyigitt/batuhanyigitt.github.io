import copy
import json
import secrets
import threading

from commerceflow.pipeline import IngestStatus, ingest_woocommerce_webhook
from commerceflow.security.webhook import sign
from commerceflow.store.memory import InMemoryStore

SECRET = secrets.token_urlsafe(24)


def deliver(store, payload, topic="order.updated", secret=SECRET, signature=None, raw=None):
    body = raw if raw is not None else json.dumps(payload).encode()
    headers = {
        "X-WC-Webhook-Topic": topic,
        "X-WC-Webhook-Signature": signature if signature is not None else sign(body, secret),
        "X-WC-Webhook-Delivery-ID": "42",
    }
    return ingest_woocommerce_webhook(store, SECRET, body, headers)


def test_valid_order_is_accepted_and_stored(order_payloads):
    store = InMemoryStore()
    result = deliver(store, order_payloads[1001])
    assert result.status == IngestStatus.ACCEPTED
    assert store.get_order(1001).status == "processing"
    assert store.count_events() == 1


def test_same_event_twice_is_a_duplicate(order_payloads):
    store = InMemoryStore()
    assert deliver(store, order_payloads[1001]).status == IngestStatus.ACCEPTED
    assert deliver(store, order_payloads[1001]).status == IngestStatus.DUPLICATE
    assert store.count_events() == 1


def test_ten_concurrent_duplicates_create_one_event(order_payloads):
    store = InMemoryStore()
    barrier = threading.Barrier(10)
    results = []

    def worker():
        barrier.wait()  # release all threads at the same moment
        results.append(deliver(store, order_payloads[1001]).status)

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(IngestStatus.ACCEPTED) == 1
    assert results.count(IngestStatus.DUPLICATE) == 9
    assert store.count_events() == 1


def test_tampered_body_is_rejected_and_not_stored(order_payloads):
    store = InMemoryStore()
    body = json.dumps(order_payloads[1001]).encode()
    signature = sign(body, SECRET)
    tampered = body.replace(b'"186.96"', b'"1.00"')
    result = deliver(store, None, raw=tampered, signature=signature)
    assert result.status == IngestStatus.INVALID_SIGNATURE
    assert store.count_events() == 0


def test_missing_signature_is_rejected(order_payloads):
    assert deliver(InMemoryStore(), order_payloads[1001], signature="").status == IngestStatus.INVALID_SIGNATURE


def test_ping_is_acknowledged_without_storing():
    store = InMemoryStore()
    assert deliver(store, None, raw=b"webhook_id=7").status == IngestStatus.PING
    assert store.count_events() == 0


def test_invalid_payload_and_other_topics(order_payloads):
    store = InMemoryStore()
    bad = copy.deepcopy(order_payloads[1001])
    bad["total"] = "-5.00"
    assert deliver(store, bad).status == IngestStatus.INVALID_PAYLOAD
    assert deliver(store, None, raw=b"not json").status == IngestStatus.INVALID_PAYLOAD
    assert deliver(store, {"id": 1}, topic="product.updated").status == IngestStatus.IGNORED_TOPIC
    assert store.count_events() == 0


def test_older_state_does_not_overwrite_newer(order_payloads):
    store = InMemoryStore()
    newer = copy.deepcopy(order_payloads[1001])
    newer["status"] = "completed"
    newer["date_modified_gmt"] = "2026-12-03T10:00:00"
    older = copy.deepcopy(order_payloads[1001])  # modified earlier, arrives later
    assert deliver(store, newer).status == IngestStatus.ACCEPTED
    assert deliver(store, older).status == IngestStatus.ACCEPTED  # new event, recorded for audit...
    assert store.get_order(1001).status == "completed"            # ...but the order keeps the newer state


def test_t08_sync_restart(tmp_path, monkeypatch, order_payloads, capsys, caplog):
    from argparse import Namespace
    from collections import Counter
    from datetime import UTC, datetime
    from decimal import Decimal

    from agentready_gateway.contribution import ReturnEvent
    from agentready_gateway.insights import BASKET_HEADER, batch_report

    from commerceflow import cli
    from commerceflow.config import Settings
    from commerceflow.integrations.woo_client import WooClient
    from commerceflow.testing import ScriptedTransport, json_response

    settings = Settings(database_url="test", woo_base_url="https://shop.example",
                        woo_auth_user="test", woo_auth_password="test")
    cursor = tmp_path / "orders"
    original = "https://shop.example\n2026-01-01T00:00:00+00:00"
    cursor.write_text(original)
    args = Namespace(cursor=str(cursor), once=True)
    store = InMemoryStore()
    monkeypatch.setattr(store, "close", lambda: None, raising=False)
    monkeypatch.setattr("commerceflow.store.postgres.PostgresStore", lambda *a, **kw: store)
    orders = [dict(order_payloads[1001], id=i, number=str(i)) for i in range(1001, 1006)]
    orders[0]["refunds"] = [{"id": 42, "total": "-10.00"}]
    pages = [json_response(orders[i:i + 2], headers={"X-WP-TotalPages": "3"}) for i in (0, 2, 4)]
    transport = ScriptedTransport(script=[pages[0], *[json_response({}, status=503) for _ in range(4)],
                                          *pages, pages[0], json_response(orders[2:4])])
    retries = []
    client = WooClient(settings.woo_base_url, "test", "test", transport, per_page=2, sleep=retries.append)
    monkeypatch.setattr(cli, "woo_client", lambda _: client)
    assert cli.cmd_sync(settings, args) == 1
    assert cursor.read_text() == original and store.list_order_ids() == [1001, 1002]
    assert len(retries) == 3 and original.splitlines()[1] in caplog.text
    assert deliver(store, orders[0]).status == IngestStatus.DUPLICATE
    newer = dict(orders[2], status="completed", date_modified_gmt="2026-12-03T10:00:00")
    assert deliver(store, newer).status == IngestStatus.ACCEPTED
    start = datetime.now(UTC)
    assert cli.cmd_sync(settings, args) == 0
    saved = cursor.read_text()
    stamp = saved.splitlines()[1]
    assert start <= datetime.fromisoformat(stamp) <= datetime.now(UTC)
    assert [r.params["page"] for r in transport.requests] == [1, 2, 2, 2, 2, 1, 2, 3]
    assert {r.params["modified_after"] for r in transport.requests} == {"2025-12-31T23:55:00"}
    assert store.list_order_ids() == list(range(1001, 1006))
    assert store.get_order(1003).status == "completed"
    assert cli.cmd_sync(settings, args) == 1  # missing page count
    assert cursor.read_text() == saved and stamp in caplog.text
    assert cli.cmd_sync(settings, Namespace(cursor=str(cursor), status=True)) == 0
    assert stamp in capsys.readouterr().out

    # Independent CSV baseline, tax-exclusive grosz. Synthetic goods cost 20 PLN/unit.
    rows = [BASKET_HEADER]
    for oid in range(1001, 1006):
        for line in ("1,a,,2,9800", "2,b,,1,3900"):
            rows.append(f"{oid},{line},2000,import,2026-01-01T00:00:00Z,2026-12-02T01:17:00Z,PLN,1500,0,0,0")
    refund = ReturnEvent(order_id="1001", refund_id="42", line_id="1", qty=0, product_amount=1000,
                         shipping_amount=0, extra_cost=0, condition="unknown", occurred_at=datetime(2026, 12, 4, tzinfo=UTC))
    csv = batch_report("\n".join(rows), "PLN", 0, 10, [refund])
    assert csv["accepted_orders"] == len(store.list_order_ids())
    totals = Counter()
    for row in csv["orders"]:
        order = store.get_order(int(row["order_id"]))
        lines = order.data["lines"]
        shipping = int(Decimal(order.data["shipping_total"]) * 100)
        refunds = orders[order.external_id - 1001].get("refunds", [])
        net = shipping + sum(int(Decimal(x["line_total"]) * 100) - 2000 * x["quantity"] for x in lines)
        net += sum(int(Decimal(x["total"]) * 100) for x in refunds)
        expected = (row["line_count"], row["breakdown"]["shipping_collected"], row["contribution"], len(row["ledger"]))
        assert (len(lines), shipping, net, len(refunds)) == expected, (order.external_id, order.modified_at)
        totals.update(lines=len(lines), shipping=shipping, contribution=net, refunds=len(refunds))
    assert totals == dict(lines=10, shipping=7500, contribution=45000, refunds=1)
    assert csv["contribution"] == totals["contribution"]
