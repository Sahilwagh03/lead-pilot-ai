"""Phone number normalization. Stored format: E.164 digits without '+', as Meta sends `wa_id`."""

import re

_MIN_DIGITS = 8
_MAX_DIGITS = 15


def digits_only(raw: str | None) -> str:
    """Strip everything but digits (and a 'whatsapp:' prefix). For numbers that already carry a country code."""
    if not raw:
        return ""
    return re.sub(r"\D", "", str(raw).replace("whatsapp:", ""))


def normalize_phone(raw: object, default_country_code: str = "91") -> str | None:
    """Normalize a user-supplied number (imports, forms) to E.164 digits, or None if invalid.

    Handles spaces/dashes/brackets, a leading '+' or '00', a national trunk '0',
    and Excel numbers stored as floats (e.g. 9876543210.0 or '9.87654321E9').
    Numbers without a country code get `default_country_code` (10-digit national numbers).
    """
    if raw is None:
        return None
    if isinstance(raw, float):
        if raw != raw or raw <= 0:  # NaN / negative
            return None
        raw = f"{raw:.0f}"
    text = str(raw).strip().replace("whatsapp:", "")
    if not text:
        return None
    if re.fullmatch(r"\d+(\.\d+)?[eE]\+?\d+", text):  # scientific notation from spreadsheets
        try:
            text = f"{float(text):.0f}"
        except ValueError:
            return None
    has_plus = text.startswith("+")
    digits = re.sub(r"\D", "", text)
    if not digits:
        return None

    cc = digits_only(default_country_code)
    if has_plus:
        pass
    elif digits.startswith("00"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0") and cc:
        digits = cc + digits[1:]
    elif len(digits) == 10 and cc:
        digits = cc + digits

    if not (_MIN_DIGITS <= len(digits) <= _MAX_DIGITS) or digits.startswith("0"):
        return None
    return digits
