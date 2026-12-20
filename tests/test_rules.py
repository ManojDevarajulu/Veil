import socket

import pytest

from veil.rules import detect_rules
from veil.types import Category


@pytest.mark.parametrize("text,value,category", [
    ("Email jo@example.org today", "jo@example.org", Category.EMAIL),
    ("MRN: 55812934", "55812934", Category.MRN),
    ("SSN 219-09-9999", "219-09-9999", Category.SSN),
    ("Health plan ID HP-4471-220", "HP-4471-220", Category.HEALTH_PLAN_ID),
    ("Fax (212) 555-0147", "(212) 555-0147", Category.FAX),
    ("from 192.168.4.20", "192.168.4.20", Category.IP),
])
def test_finds_identifier(text, value, category):
    assert (value, category) in [(text[s.start:s.end], s.category) for s in detect_rules(text)]


def test_every_span_comes_from_rules():
    spans = detect_rules("Mary Jones, MRN: 55812934, see https://clinic.example.org/p/1")
    assert spans and all(s.source == "rules" for s in spans)


def test_empty_text_gives_nothing():
    assert detect_rules("") == []
    assert detect_rules("   \r\n ") == []


def test_email_and_url_checks_make_no_network_calls(monkeypatch):
    detect_rules("warm up")  # build the engine first; loading spaCy is local

    def refuse(*args, **kwargs):
        raise AssertionError("network call attempted")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    text = "Write to jo@example.co.uk or visit https://www.example.co.uk/x"
    found = {(text[s.start:s.end], s.category) for s in detect_rules(text)}
    assert ("jo@example.co.uk", Category.EMAIL) in found
    assert any(c == Category.URL for _, c in found)


def test_keyword_pattern_wins_over_overlapping_guess():
    text = "93 year old woman, DOB: 12/05/1931"
    found = [(text[s.start:s.end], s.category) for s in detect_rules(text)]
    assert ("93", Category.AGE) in found
    assert ("12/05/1931", Category.DOB) in found
    assert not any(v == "93 year old" for v, _ in found)
    assert not any(c == Category.DATE and v == "12/05/1931" for v, c in found)


def test_note_headers_are_not_identifiers():
    text = "DOB: 12/05/1980. MRN: 55812934."
    assert all(text[s.start:s.end] not in {"DOB", "MRN"} for s in detect_rules(text))


def found_in(text):
    return [(text[s.start:s.end], s.category) for s in detect_rules(text)]


def test_pattern_match_beats_a_language_model_guess():
    text = "Phone (312) 555-0198."
    found = found_in(text)
    assert ("(312) 555-0198", Category.PHONE) in found
    assert not any(c == Category.DATE for _, c in found)


def test_durations_are_not_dates():
    text = "She visits weekly. Follow up in 6 weeks. Seen on 4 March 2026."
    dates = [v for v, c in found_in(text) if c == Category.DATE]
    assert "weekly" not in dates and "6 weeks" not in dates
    assert any("March" in v for v in dates)


def test_names_hold_no_digits_or_relation_words():
    text = "Daughter Mira Okonkwo visits. Ref 908172 noted."
    names = [v for v, c in found_in(text) if c == Category.NAME]
    assert "Mira Okonkwo" in names
    assert not any(any(ch.isdigit() for ch in v) for v in names)
