import pytest

from veil.types import Category, Finding, Span


def test_span_rejects_empty_range():
    with pytest.raises(ValueError):
        Span(5, 5, Category.NAME, 0.9, "rules")


def test_span_rejects_unknown_source():
    with pytest.raises(ValueError):
        Span(0, 4, Category.NAME, 0.9, "presidio")


def test_finding_id_is_range():
    f = Finding.make(3, 9, Category.DATE, needs_review=False, reason="", sources=("rules",))
    assert f.id == "3-9"
