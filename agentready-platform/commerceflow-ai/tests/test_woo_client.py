import pytest

from commerceflow.integrations.woo_client import WooApiError, WooClient
from commerceflow.testing import ScriptedTransport, json_response


def make_client(transport):
    return WooClient("http://shop.test/", "ck_read", "cs_read", transport, per_page=2)


def test_pagination_collects_all_orders_once():
    transport = ScriptedTransport(script=[
        json_response([{"id": 1}, {"id": 2}], headers={"X-WP-TotalPages": "3"}),
        json_response([{"id": 2}, {"id": 3}], headers={"X-WP-TotalPages": "3"}),  # id 2 shifted pages
        json_response([{"id": 4}], headers={"X-WP-TotalPages": "3"}),
    ])
    ids = [o["id"] for o in make_client(transport).iter_orders()]
    assert ids == [1, 2, 3, 4]
    assert [r.params["page"] for r in transport.requests] == [1, 2, 3]
    assert transport.requests[0].url == "http://shop.test/wp-json/wc/v3/orders"
    assert transport.requests[0].auth == ("ck_read", "cs_read")


def test_stops_on_empty_page_even_if_header_lies():
    transport = ScriptedTransport(script=[
        json_response([{"id": 1}], headers={"X-WP-TotalPages": "9"}),
        json_response([], headers={"X-WP-TotalPages": "9"}),
    ])
    assert [o["id"] for o in make_client(transport).iter_orders()] == [1]


def test_http_error_raises_with_status():
    transport = ScriptedTransport(script=[json_response({"code": "woocommerce_rest_cannot_view"}, status=401)])
    with pytest.raises(WooApiError) as exc:
        make_client(transport).get_order(5)
    assert exc.value.status == 401


@pytest.mark.parametrize("data,headers", [
    ([], {"X-WP-TotalPages": "3"}),
    ([{"id": 1}, {"id": 2}], {}),
    ({"error": "unavailable"}, {}),
    ([{"id": True}], {"X-WP-TotalPages": "1"}),
])
def test_sync_refuses_incomplete_or_invalid_pages(data, headers):
    client = make_client(ScriptedTransport(script=[json_response(data, headers=headers)]))
    with pytest.raises(WooApiError):
        list(client.iter_orders(strict=True))


def test_invalid_order_keeps_sync_cursor(tmp_path, monkeypatch):
    from argparse import Namespace
    from unittest.mock import Mock

    from commerceflow import cli
    from commerceflow.config import Settings

    cursor = tmp_path / "orders"
    original = "https://shop.example\n2026-01-01T00:00:00+00:00"
    cursor.write_text(original)
    settings = Settings(database_url="test", woo_base_url="https://shop.example",
                        woo_auth_user="test", woo_auth_password="test")
    client = Mock()
    client.iter_orders.return_value = [{"id": 123, "total": "invalid"}]
    monkeypatch.setattr(cli, "woo_client", lambda _: client)
    monkeypatch.setattr("commerceflow.store.postgres.PostgresStore", Mock())
    assert cli.cmd_sync(settings, Namespace(cursor=str(cursor), once=True)) == 1
    assert cursor.read_text() == original


def test_sync_refuses_shifted_pages_before_advancing_cursor():
    transport = ScriptedTransport(script=[
        json_response([{"id": 1}, {"id": 2}], headers={"X-WP-TotalPages": "2"}),
        json_response([{"id": 2}, {"id": 3}], headers={"X-WP-TotalPages": "2"}),
    ])
    with pytest.raises(WooApiError):
        list(make_client(transport).iter_orders(strict=True))


def test_sync_accepts_complete_pages_and_empty_store():
    transport = ScriptedTransport(script=[
        json_response([{"id": 1}, {"id": 2}], headers={"X-WP-TotalPages": "2"}),
        json_response([{"id": 3}], headers={"X-WP-TotalPages": "2"}),
        json_response([], headers={"X-WP-TotalPages": "0"}),
    ])
    client = make_client(transport)
    assert [item["id"] for item in client.iter_orders(strict=True)] == [1, 2, 3]
    assert list(client.iter_orders(strict=True)) == []


def test_sync_rejects_concurrent_run(tmp_path, monkeypatch):
    from argparse import Namespace
    from unittest.mock import Mock

    from commerceflow import cli

    settings = Mock(woo_base_url="https://shop.example")
    args = Namespace(cursor=str(tmp_path / "orders"), once=True)

    def reconcile(*_):
        assert cli.cmd_sync(settings, args) == 1
        return 0

    monkeypatch.setattr(cli, "cmd_reconcile", reconcile)
    assert cli.cmd_sync(settings, args) == 0


def test_sync_status_is_read_only(tmp_path, capsys):
    from argparse import Namespace

    from commerceflow import cli
    from commerceflow.config import Settings

    cursor = tmp_path / "orders"
    args = Namespace(cursor=str(cursor), status=True)
    settings = Settings(woo_base_url="https://shop.example")
    assert cli.cmd_sync(settings, args) == 0
    assert "none" in capsys.readouterr().out and not cursor.exists()
    for invalid in ("https://other.example\n2026-01-01T00:00:00Z", "bad",
                    "https://shop.example\n2099-01-01T00:00:00Z"):
        cursor.write_text(invalid)
        assert cli.cmd_sync(settings, args) == 1
        assert cursor.read_text() == invalid and not capsys.readouterr().out
