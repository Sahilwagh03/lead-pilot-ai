"""Phase 3 foundations: phone normalization, opt-out keywords, template rendering, media sniffing."""

import struct
from types import SimpleNamespace

import pytest

from app.services.messaging.media import _sniff_mime, image_size
from app.services.messaging.opt_out import OptOutSource, clear_opt_out, mark_opted_out, matches_keyword
from app.services.messaging.phone import digits_only, normalize_phone
from app.services.messaging.template_renderer import (
    RenderContext,
    build_components,
    missing_variables,
    render_preview,
    resolve_variables,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("98765 43210", "919876543210"),
        ("+91-98765-43210", "919876543210"),
        ("09876543210", "919876543210"),
        ("0091 98765 43210", "919876543210"),
        (9876543210.0, "919876543210"),
        ("9.87654321E9", "919876543210"),
        ("+1 (415) 555-0100", "14155550100"),
        ("whatsapp:+919876543210", "919876543210"),
        ("12345", None),
        ("", None),
        (None, None),
        ("abc", None),
    ],
)
def test_normalize_phone(raw, expected):
    assert normalize_phone(raw) == expected


def test_digits_only_keeps_country_code_as_is():
    # Inbound wa_id already has a country code; never prepend one (e.g. Singapore 65 + 8 digits).
    assert digits_only("6591234567") == "6591234567"


@pytest.mark.parametrize("text", ["STOP", "stop!", "  Band   karo ", "Unsubscribe.", "opt out 🙏"])
def test_opt_out_keywords_match(text):
    assert matches_keyword(text, ["stop", "unsubscribe", "opt out", "band karo"])


@pytest.mark.parametrize("text", ["please don't stop the offers", "stopping by later", "", None])
def test_opt_out_needs_whole_message(text):
    assert not matches_keyword(text, ["stop"])


def test_mark_and_clear_opt_out():
    lead = SimpleNamespace(id="x", marketing_opt_out_at=None, marketing_opt_out_source=None)
    assert mark_opted_out(lead, OptOutSource.KEYWORD) is True
    assert mark_opted_out(lead, OptOutSource.AGENT) is False  # first source wins
    assert lead.marketing_opt_out_source == OptOutSource.KEYWORD
    clear_opt_out(lead)
    assert lead.marketing_opt_out_at is None


SNAPSHOT = {
    "header_format": "TEXT",
    "header_text": "Hi {{1}}",
    "body_text": "Your {{1}} is {{2}} off till {{3}}.",
    "footer_text": "Reply STOP to unsubscribe",
}


def _lead(**kw):
    base = {"name": "Rahul Sharma", "custom_fields": {"fav_dish": "Paneer tikka"}, "qualification": None}
    return SimpleNamespace(**{**base, **kw})


def test_resolve_and_render():
    mapping = {
        "header.1": {"source": "LEAD_FIRST_NAME", "fallback": "there"},
        "body.1": {"source": "CUSTOM_FIELD", "key": "fav_dish", "fallback": "favourite dish"},
        "body.2": {"source": "STATIC", "value": "20%"},
        "body.3": {"source": "STATIC", "value": "Sunday\n11 PM"},
    }
    values = resolve_variables(mapping, _lead(), RenderContext())
    assert values == {"header.1": "Rahul", "body.1": "Paneer tikka", "body.2": "20%", "body.3": "Sunday 11 PM"}
    assert missing_variables(SNAPSHOT, values) == []
    comps = build_components(SNAPSHOT, values)
    assert comps[0] == {"type": "header", "parameters": [{"type": "text", "text": "Rahul"}]}
    assert [p["text"] for p in comps[1]["parameters"]] == ["Paneer tikka", "20%", "Sunday 11 PM"]
    assert render_preview(SNAPSHOT, values).startswith("*Hi Rahul*\n\nYour Paneer tikka is 20% off till Sunday 11 PM.")


def test_fallbacks_and_missing():
    mapping = {"header.1": {"source": "LEAD_NAME", "fallback": "there"}, "body.1": {"source": "CUSTOM_FIELD", "key": "nope"}}
    values = resolve_variables(mapping, _lead(name=None), RenderContext())
    assert values["header.1"] == "there"
    assert set(missing_variables(SNAPSHOT, values)) == {"body.1", "body.2", "body.3"}


def test_image_header_components():
    snap = {"header_format": "IMAGE", "body_text": "Weekend buffet {{1}}"}
    comps = build_components(snap, {"body.1": "₹499"}, {"kind": "IMAGE", "id": "123"})
    assert comps[0] == {"type": "header", "parameters": [{"type": "image", "image": {"id": "123"}}]}
    doc = build_components({"header_format": "DOCUMENT", "body_text": "Menu"}, {}, {"link": "https://x/m.pdf", "filename": "Menu.pdf"})
    assert doc[0]["parameters"][0]["document"] == {"link": "https://x/m.pdf", "filename": "Menu.pdf"}
    with pytest.raises(ValueError):
        build_components(snap, {"body.1": "x"}, None)


def test_media_sniffing_and_png_size():
    png = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + struct.pack(">II", 1200, 628) + b"\x00" * 10
    assert _sniff_mime(png) == "image/png"
    assert image_size(png, "image/png") == (1200, 628)
    assert _sniff_mime(b"%PDF-1.7 ...") == "application/pdf"
    assert _sniff_mime(b"GIF89a") is None
