# ruff: noqa: E501
"""Personal parts disappear from a support message. The problem stays readable."""

import pytest

from commerceflow.llm.mask import mask_message


@pytest.mark.parametrize(("text", "hidden", "kept"), [
    ("Reklamacja: kubek pęknięty. Iwo Kopyto, 608 804 072", ["Iwo", "Kopyto", "608"], ["kubek pęknięty"]),
    ("Paczka dla Rozalia Mazik, plac Floriana 9 m. 4, 40-001 Katowice", ["Rozalia", "Mazik", "Floriana", "40-001"], ["Paczka"]),
    ("Selam, yanlış renk gelmiş. Alıcı Nurullah Korutürk, Gül Sok. No: 5 Daire 3, 34710 Kadıköy/İstanbul",
     ["Nurullah", "Korutürk", "Gül", "34710", "Kadıköy"], ["yanlış renk gelmiş"]),
    ("Faturada adım yanlış yazılmış", [], ["Faturada adım yanlış yazılmış"]),
    ("Ben Ayşe Demir, öğütücü çalışmıyor", ["Ayşe", "Demir"], ["öğütücü çalışmıyor"]),
    ("Es fehlt eine Packung Bohnen.\nMit freundlichen Grüßen\nJost van der Dussen", ["Jost", "Dussen"], ["eine Packung Bohnen"]),
    ("Die Mühle ist defekt. Kundin: Frida Trupp, Koch-Allee 3, 24811 Olpe", ["Frida", "Trupp", "Allee", "Olpe"], ["Mühle ist defekt"]),
    ("The kettle leaks. June O'Connor, 12 Baker Street, London NW1 6XE", ["June", "Connor", "Baker", "6XE"], ["kettle leaks"]),
    ("Signed for by Ben Carter and I do not know him", ["Ben", "Carter"], ["Signed for by"]),
    ("Refund to PL61 1090 1014 0000 0712 1981 2874 or card 4111 1111 1111 1111", ["1090", "4111", "PL61"], ["Refund to"]),
    ("See https://example.com/t/PRIVATE and @private_handle", ["PRIVATE", "private_handle"], ["See"]),
])
def test_personal_parts_are_hidden(text, hidden, kept):
    masked = mask_message(text)
    assert masked is not None
    assert not [part for part in hidden if part in masked], masked
    assert all(part in masked for part in kept), masked


def test_dates_prices_and_products_survive():
    text = "Order #1009 from 2026-12-01 cost 1 249,00 zł, two cups arrived on 05.12.2026"
    assert mask_message(text) == text


def test_known_customer_is_hidden_in_lower_case_and_with_endings():
    masked = mask_message("paczka dla kowalskiego i ayşe'nin", ["Jan Kowalski", "Ayşe Su"])
    assert masked is not None and "kowalsk" not in masked and "ayşe" not in masked
