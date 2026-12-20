from datetime import date

import pytest

from veil.policy import apply
from veil.types import Category, Finding

TODAY = date(2026, 12, 19)


def finding(text, value, category, nth=0):
    start = -1
    for _ in range(nth + 1):
        start = text.index(value, start + 1)
    return Finding.make(start, start + len(value), category, needs_review=False, reason="", sources=("rules",))


def run(text, value, category, profile):
    return apply(text, [finding(text, value, category)], profile, TODAY)


@pytest.mark.parametrize("value,category,profile,expected", [
    ("03/04/2026", Category.DATE, "us", "2026"),
    ("4 March", Category.DATE, "us", "[DATE]"),
    ("12/05/1931", Category.DOB, "us", "[DATE]"),
    ("12/05/1980", Category.DOB, "us", "1980"),
    ("93", Category.AGE, "us", "90+"),
    ("54", Category.AGE, "us", "54"),
    ("54", Category.AGE, "eu", "50-59"),
    ("10027", Category.POSTCODE, "us", "[POSTCODE]"),
    ("nurse", Category.OCCUPATION, "us", "nurse"),
    ("nurse", Category.OCCUPATION, "eu", "[OCCUPATION]"),
])
def test_rewrite(value, category, profile, expected):
    assert run(value, value, category, profile) == expected


@pytest.mark.parametrize("category", [c for c in Category if c not in (Category.OCCUPATION, Category.SENSITIVE_TRAIT, Category.AGE)])
def test_us_changes_every_identifier_kind(category):
    assert run("Q-77Z", "Q-77Z", category, "us") != "Q-77Z"


@pytest.mark.parametrize("category", list(Category))
def test_eu_changes_every_kind(category):
    assert run("Q-77Z", "Q-77Z", category, "eu") != "Q-77Z"


def test_us_keeps_sensitive_traits_and_removes_organisations():
    assert run("Catholic", "Catholic", Category.SENSITIVE_TRAIT, "us") == "Catholic"
    assert run("Mercy Hospital", "Mercy Hospital", Category.ORGANIZATION, "us") == "[ORGANIZATION]"


def test_eu_numbers_repeated_people():
    text = "Ann saw Bo. Ann left."
    found = [finding(text, "Ann", Category.NAME), finding(text, "Bo", Category.NAME), finding(text, "Ann", Category.NAME, nth=1)]
    assert apply(text, found, "eu", TODAY) == "[NAME_1] saw [NAME_2]. [NAME_1] left."


def test_us_names_are_not_numbered():
    text = "Ann saw Bo."
    found = [finding(text, "Ann", Category.NAME), finding(text, "Bo", Category.NAME)]
    assert apply(text, found, "us", TODAY) == "[NAME] saw [NAME]."


def test_crlf_and_emoji_around_a_finding_are_untouched():
    text = "🙂 Line one\r\nSeen by Zoë O'Brien-Nguyễn\r\n🙂 end"
    out = apply(text, [finding(text, "Zoë O'Brien-Nguyễn", Category.NAME)], "us", TODAY)
    assert out == "🙂 Line one\r\nSeen by [NAME]\r\n🙂 end"


def test_eu_ages_over_89_are_not_banded_open_ended():
    assert run("95", "95", Category.AGE, "eu") == "90+"


def test_no_findings_returns_text_unchanged():
    assert apply("plain text", [], "eu", TODAY) == "plain text"


def test_unknown_profile_is_rejected():
    with pytest.raises(ValueError):
        apply("x", [], "uk", TODAY)


def test_us_age_range_that_holds_more_than_an_age_is_not_kept():
    assert run("54 Mary Hale", "54 Mary Hale", Category.AGE, "us") == "[AGE]"
    assert run("54 year old", "54 year old", Category.AGE, "us") == "54 year old"
