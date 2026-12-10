"""Unit tests for lead import, quiet hours, broadcasts and automation helpers (Phase 3)."""

from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

from app.core.exceptions import BadRequestException
from app.services.automations.engine import _next_occurrence
from app.services.imports.parsers import parse_bytes, rewrite_google_url
from app.services.imports.service import convert_value, heuristic_mapping, normalize_row, parse_date
from app.services.messaging.quiet_hours import next_allowed_time
from app.services.messaging.sender import fill_text
from app.services.messaging.template_renderer import RenderContext


def _cfg(enabled=True, start="21:00", end="09:00", tz="Asia/Kolkata"):
    return SimpleNamespace(quiet_hours_enabled=enabled, quiet_hours_start=start, quiet_hours_end=end, timezone=tz)


def test_quiet_hours_off_by_default_allows_any_time():
    night = datetime(2026, 1, 1, 18, 0, tzinfo=timezone.utc)  # 23:30 IST
    assert next_allowed_time(_cfg(enabled=False), night) is None


def test_quiet_hours_overnight_window_defers_to_end():
    night = datetime(2026, 1, 1, 18, 0, tzinfo=timezone.utc)  # 23:30 IST
    resume = next_allowed_time(_cfg(), night)
    assert resume == datetime(2026, 1, 2, 3, 30, tzinfo=timezone.utc)  # 09:00 IST


def test_quiet_hours_outside_window_and_ignore_flag():
    noon = datetime(2026, 1, 1, 6, 30, tzinfo=timezone.utc)  # 12:00 IST
    assert next_allowed_time(_cfg(), noon) is None
    night = datetime(2026, 1, 1, 18, 0, tzinfo=timezone.utc)
    assert next_allowed_time(_cfg(), night, ignore=True) is None


def test_csv_parsing_with_header_and_excel_style_numbers():
    parsed = parse_bytes(b"Name;Mobile\nAsha;9.87654321E9\n", "list.csv")
    assert parsed.headers == ["Name", "Mobile"]
    assert parsed.rows == [["Asha", "9.87654321E9"]]


def test_headerless_list_gets_synthetic_columns():
    parsed = parse_bytes(b"Asha,9876543210\nRavi,9123456789\n", "list.csv")
    assert parsed.headers == ["Column 1", "Column 2"]
    assert len(parsed.rows) == 2


def test_plain_text_goes_to_ai_extraction():
    parsed = parse_bytes(b"Call Asha on 98765 43210 about catering", "notes.txt")
    assert not parsed.is_table and "Asha" in parsed.text


def test_old_xls_rejected_with_help():
    with pytest.raises(BadRequestException):
        parse_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1rest", "old.xls")


def test_google_links_rewritten_to_exports():
    url, kind = rewrite_google_url("https://docs.google.com/spreadsheets/d/abc123/edit#gid=42")
    assert kind == "GSHEET" and url.endswith("/export?format=csv&gid=42")
    url, kind = rewrite_google_url("https://docs.google.com/document/d/xyz/edit")
    assert kind == "GDOC" and url.endswith("format=txt")


def test_heuristic_mapping_finds_phone_name_and_custom_fields():
    m = heuristic_mapping(["S.No", "Naam", "Mobile No", "Fav Dish", "Visits"],
                          [["1", "Asha", "9876543210", "Biryani", "4"]])
    targets = [c.target for c in m.columns]
    assert targets == ["ignore", "name", "whatsapp_phone", "custom_field", "custom_field"]
    assert m.columns[4].field_type == "NUMBER"


def test_normalize_row_builds_lead_fields():
    mapping = [
        {"column_index": 0, "target": "first_name"}, {"column_index": 1, "target": "last_name"},
        {"column_index": 2, "target": "whatsapp_phone"}, {"column_index": 3, "target": "tag"},
        {"column_index": 4, "target": "custom_field", "custom_key": "birthday", "field_type": "DATE"},
    ]
    norm, errors = normalize_row(["Asha", "Rao", "098765 43210", "VIP, Regular", "21/07/1995"], mapping, "91")
    assert errors == []
    assert norm["name"] == "Asha Rao" and norm["whatsapp_phone"] == "919876543210"
    assert norm["tags"] == ["VIP", "Regular"] and norm["custom"] == {"birthday": "1995-07-21"}


def test_normalize_row_reports_bad_phone():
    _, errors = normalize_row(["x", "123"], [{"column_index": 1, "target": "whatsapp_phone"}], "91")
    assert errors and "Invalid phone" in errors[0]


def test_value_conversion():
    assert convert_value("1,200", "NUMBER") == 1200
    assert convert_value("Yes", "BOOLEAN") is True
    assert parse_date("12 Mar") == "1900-03-12"  # birthday without a year
    assert parse_date("45000") == "2023-03-15"  # Excel serial date


def test_custom_date_next_occurrence_yearly_and_offset():
    today = date(2026, 3, 10)
    assert _next_occurrence("1990-03-12", 0, True, today) == date(2026, 3, 12)
    assert _next_occurrence("1990-03-12", -2, True, today) == date(2026, 3, 10)
    assert _next_occurrence("1990-01-01", 0, True, today) == date(2027, 1, 1)
    assert _next_occurrence("2026-03-01", 0, False, today) is None


def test_fill_text_placeholders():
    lead = SimpleNamespace(name="Asha Rao", custom_fields={"fav_dish": "Biryani"})
    out = fill_text("Hi {{first_name}}, your {{fav_dish}} awaits at {{business_name}}{{unknown}}",
                    lead, RenderContext(business_name="Spice Hub"))
    assert out == "Hi Asha, your Biryani awaits at Spice Hub"
