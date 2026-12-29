"""Orders with an address that no parcel can reach, or a name typed at random, never become "ready to ship"."""

import copy

import pytest

from commerceflow.domain.address import check_address, check_name, looks_random
from commerceflow.domain.models import DeliveryAddress
from commerceflow.domain.normalize import normalize_payload
from commerceflow.domain.rules import Route, evaluate


def look(street, postcode, city, country="PL"):
    return check_address(DeliveryAddress(name="Anna Nowak", street=street, postcode=postcode, city=city,
                                         country=country))


@pytest.mark.parametrize("address", [
    ("Leśna 8", "60-101", "Poznań"), ("al. Jana Pawła II 27", "00-867", "Warszawa"),
    ("ul. 3 Maja 5/7", "40-096", "katowice"), ("Konstytucji 3 Maja 1", "31042", "Krakow"),
    ("Wólka Mała 12", "05-530", "Góra Kalwaria"), ("Marszałkowska 10", "00-590", "Warsaw"),
    ("Świętokrzyska 31/33", "00-001", "Warszawa"),  # the postcode of one post office, on no list
    ("Polna 3", "80-001", "Gdnask"),  # one typing mistake is not an invented town
    ("Lindenstr. 14", "10969", "Berlin", "DE"), ("Goethestraße 1", "80331", "Muenchen", "DE"),
    ("Dlouhá 5", "110 00", "Praha", "CZ"),
    ("The Old Barn", "SW1A 1AA", "London", "GB"), ("12 Rue de la Paix", "75002", "Paris", "FR"),
])
def test_real_addresses_pass(address):
    assert look(*address) == []


@pytest.mark.parametrize(("address", "reasons"), [
    (("sdfsdf", "00-999", "asdasd"), ["postcode_unknown", "town_unknown", "no_house_number", "street_random"]),
    (("Długa 4", "12-345", "Kraków"), ["postcode_unknown"]),
    (("Długa 4", "abc", "Kraków"), ["postcode_format"]),
    (("Długa 4", "31-042", "Gdańsk"), ["town_postcode"]),
    (("Długa 4", "31-042", "Istanbul"), ["town_unknown"]),
    (("Długa", "31-042", "Kraków"), ["no_house_number"]),
    (("", "31-042", "Kraków"), ["address_missing"]),
    (("dfgdfg 3", "75002", "Paris", "FR"), ["street_random"]),
])
def test_what_is_wrong_is_named(address, reasons):
    assert look(*address) == reasons


def test_names():
    for name in ("Kasia Maj", "Grzegorz Brzęczyszczykiewicz", "Nguyen Thi Hoa", "Şule Yılmaz", "Li Wei",
                 "MVDr. Jiří Dvořák", "Barbara Didier", "O'Connor Sean"):
        assert check_name(name) == [], name
    for name in ("asdf qwer", "dfgh sdfg", "test test", "aaaa bbbb", "Jan 123", "x y", "kjhgkjh"):
        assert check_name(name) == ["name_random"], name
    assert not looks_random("ul") and not looks_random("12")


def order(order_payloads, **shipping):
    payload = copy.deepcopy(order_payloads[1001])
    payload["shipping"].update(shipping)
    return normalize_payload(payload)


def test_a_paid_order_with_an_invented_address_waits(order_payloads):
    assert evaluate(order(order_payloads)).route is Route.FULFIL
    result = evaluate(order(order_payloads, first_name="asdf", last_name="sdfg", address_1="qweqwe", postcode="11-111",
                            city="dfgdfg"))
    assert result.route is Route.HOLD and result.needs_review
    assert result.codes == ["ADDRESS_CHECK", "NAME_CHECK"]
    assert "qweqwe" not in str(result.to_dict())  # flags reach notes and the AI: no part of the address in them


def test_nobody_decides_about_a_closed_order_and_a_voucher_has_no_address(order_payloads):
    payload = copy.deepcopy(order_payloads[1001])
    payload["shipping"].update(city="dfgdfg")
    closed = evaluate(normalize_payload({**payload, "status": "completed"}))
    assert closed.codes == ["ADDRESS_CHECK"] and not closed.needs_review  # it still says so, but nobody has to decide
    empty = dict.fromkeys(payload["shipping"], "")
    billing = {**payload["billing"], **empty, "first_name": "Jan", "last_name": "Nowak"}
    voucher = {**payload, "shipping": empty, "billing": billing, "shipping_lines": []}
    assert normalize_payload(voucher).delivery is None
    assert "ADDRESS_CHECK" not in evaluate(normalize_payload(voucher)).codes
    assert "ADDRESS_CHECK" in evaluate(normalize_payload({**voucher, "shipping_lines": [{"total": "15"}]})).codes
