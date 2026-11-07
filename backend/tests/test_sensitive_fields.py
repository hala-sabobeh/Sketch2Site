import pytest

from app.schemas import is_sensitive_field, looks_like_card_number


@pytest.mark.parametrize("label", [
    "card_number", "Card number", "cardNumber", "credit-card", "cc", "ccnumber", "cvv", "CVC", "password", "pwd",
    "passcode", "pin", "pin_code", "visa", "visa_number", "security_code", "رقم الفيزا", "الرقم السري",
    "كلمة السر", "رمز الأمان", "بطاقة",
])
def test_payment_and_login_fields_are_refused(label):
    assert is_sensitive_field(label)


@pytest.mark.parametrize("label", [
    "cardamom-latte", "discard", "postcard", "gift-card", "business card", "visa type", "enamel-pin", "name",
    "phone", "شاي بالهيل",
])
def test_ordinary_fields_are_kept(label):
    assert not is_sensitive_field(label)


@pytest.mark.parametrize("value", ["4111111111111111", "4111 1111 1111 1112", "4111-1111-1111-1112"])
def test_sixteen_digit_values_are_refused(value):
    assert looks_like_card_number(value)


@pytest.mark.parametrize("value", ["0791234567", "+962791234567", "12"])
def test_phone_numbers_are_kept(value):
    assert not looks_like_card_number(value)
