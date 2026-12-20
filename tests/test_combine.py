import pytest

from veil.combine import REVIEW_THRESHOLD, combine
from veil.types import Category, Span


def test_overlap_covers_the_wider_range():
    [f] = combine("Mary Jones", [Span(0, 4, Category.NAME, 1.0, "rules")], [Span(0, 10, Category.NAME, 0.9, "model")])
    assert (f.start, f.end, f.needs_review) == (0, 10, False)


def test_weak_model_only_find_goes_to_review():
    [f] = combine("Mary", [], [Span(0, 4, Category.NAME, 0.79, "model")])
    assert f.needs_review


def test_confident_model_only_find_is_removed_without_review():
    [f] = combine("Mary", [], [Span(0, 4, Category.NAME, REVIEW_THRESHOLD, "model")])
    assert not f.needs_review and f.sources == ("model",)


def test_disagreement_goes_to_review():
    [f] = combine("12345678", [Span(0, 8, Category.MRN, 1.0, "rules")], [Span(0, 8, Category.ACCOUNT, 0.9, "model")])
    assert f.needs_review
    assert f.category == Category.MRN


def test_unmatched_long_number_goes_to_review():
    [f] = combine("ref 908172", [], [])
    assert (f.category, f.needs_review) == (Category.OTHER_ID, True)
    assert (f.start, f.end) == (4, 10)


def test_short_numbers_and_found_numbers_are_not_extra_items():
    text = "BP 120/80, MRN 55812934"
    found = combine(text, [Span(15, 23, Category.MRN, 0.95, "rules")], [])
    assert [(text[f.start:f.end], f.category) for f in found] == [("55812934", Category.MRN)]


def test_results_are_sorted_and_never_overlap():
    rules = [Span(10, 20, Category.DATE, 0.6, "rules"), Span(0, 5, Category.NAME, 0.85, "rules")]
    model = [Span(3, 12, Category.NAME, 0.9, "model"), Span(30, 34, Category.AGE, 0.95, "model")]
    found = combine("x" * 40, rules, model)
    assert [(f.start, f.end) for f in found] == [(0, 20), (30, 34)]
    assert all(a.end <= b.start for a, b in zip(found, found[1:]))
    assert all(f.id == f"{f.start}-{f.end}" for f in found)


@pytest.mark.parametrize("kept_kind", [Category.SENSITIVE_TRAIT, Category.OCCUPATION, Category.AGE])
def test_an_identifier_is_never_relabelled_as_a_kind_the_us_rules_keep(kept_kind):
    [f] = combine("Mary Hale", [Span(0, 4, kept_kind, 1.0, "rules")], [Span(0, 9, Category.NAME, 0.99, "model")])
    assert (f.category, f.needs_review) == (Category.NAME, True)
