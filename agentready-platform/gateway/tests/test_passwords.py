import pytest

from agentready_gateway.passwords import WeakPassword, generate_password, hash_password, verify_password


def test_hash_verifies_and_hides_the_password():
    stored = hash_password("correct horse battery staple")
    assert stored.startswith("scrypt$") and "horse" not in stored
    assert verify_password("correct horse battery staple", stored)
    assert not verify_password("correct horse battery stapler", stored)
    assert hash_password("correct horse battery staple") != stored  # a new salt every time


@pytest.mark.parametrize("bad", ["", "short", "aaaaaaaaaaaaaaaa", "x" * 257])
def test_weak_passwords_are_refused(bad):
    with pytest.raises(WeakPassword):
        hash_password(bad)


MALFORMED = ["", "plain", "bcrypt$1$2$3$4$5", "scrypt$x$8$1$AAAA$AAAA", "scrypt$16384$8$1$!!$!!"]


@pytest.mark.parametrize("stored", MALFORMED)
def test_malformed_hashes_never_verify(stored):
    assert not verify_password("correct horse battery staple", stored)


def test_generated_passwords_are_strong_and_unique():
    first, second = generate_password(), generate_password()
    assert first != second
    hash_password(first)
