"""Rule sets: how each kind of identifier is rewritten.

us — HIPAA Safe Harbor identifiers (45 CFR 164.514(b)(2)). Dates keep only the year, ages
     over 89 become "90+", a birth year that shows an age over 89 is removed, all ZIP codes
     are removed. Occupation and sensitive traits are not Safe Harbor identifiers and stay.
eu — GDPR-minded: removes every kind above plus occupation and sensitive traits, puts ages
     in 10-year bands and numbers repeated people within one note. No key is kept.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Literal

from veil.types import Category, Finding

Profile = Literal["us", "eu"]
PROFILES: tuple[str, ...] = ("us", "eu")

LABELS: dict[str, str] = {
    "us": "Safe Harbor identifiers removed where detected",
    "eu": "De-identified, still treat as personal data",
}

_US_KEPT = {Category.OCCUPATION, Category.SENSITIVE_TRAIT}
_YEAR = re.compile(r"(?<!\d)(1[89]\d{2}|20\d{2})(?!\d)")
_NUMBER = re.compile(r"\d{1,3}")
OLDEST_SHOWN_AGE = 89
# Only a range that is nothing but an age may be left as written.
_PLAIN_AGE = re.compile(r"\s*\d{1,3}(?:[\s-]*(?:years?|yrs?)(?:[\s-]*old)?|\s*y/?o)?\s*", re.IGNORECASE)


def apply(
    text: str,
    findings: list[Finding],
    profile: Profile,
    today: date,
    forced: frozenset[str] = frozenset(),
) -> str:
    """Return ``text`` with every finding rewritten under ``profile``.

    Findings whose id is in ``forced`` were removed by a person, so they are never left as written.
    """
    if profile not in PROFILES:
        raise ValueError("profile must be 'us' or 'eu'")
    ordered = sorted(findings, key=lambda f: f.start)
    for a, b in zip(ordered, ordered[1:]):
        if b.start < a.end:
            raise ValueError("findings overlap")
    name_tags = _number_names(text, ordered) if profile == "eu" else {}
    out = text
    for f in reversed(ordered):  # from the end, so earlier positions stay valid
        value = text[f.start:f.end]
        new = name_tags.get(f.id) or _rewrite(value, f.category, profile, today)
        if f.id in forced and new == value:
            new = f"[{f.category.value}]"
        out = out[: f.start] + new + out[f.end :]
    return out


def _rewrite(value: str, category: Category, profile: str, today: date) -> str:
    if category in (Category.DATE, Category.DOB):
        year = _YEAR.search(value)
        if year is None:
            return "[DATE]"
        if category == Category.DOB and today.year - int(year.group()) > OLDEST_SHOWN_AGE:
            return "[DATE]"  # the birth year would show an age over 89
        return year.group()
    if category == Category.AGE:
        number = _NUMBER.search(value)
        if number is None:
            return "[AGE]"
        age = int(number.group())
        if age > OLDEST_SHOWN_AGE:
            return "90+"
        if profile == "us":
            return value if _PLAIN_AGE.fullmatch(value) else "[AGE]"
        low = age // 10 * 10
        return f"{low}-{low + 9}"
    if profile == "us" and category in _US_KEPT:
        return value
    return f"[{category.value}]"


def _number_names(text: str, findings: list[Finding]) -> dict[str, str]:
    """Give each distinct name in one note its own tag, in order of first appearance."""
    numbers: dict[str, int] = {}
    tags: dict[str, str] = {}
    for f in findings:
        if f.category != Category.NAME:
            continue
        key = " ".join(text[f.start:f.end].casefold().split())
        numbers.setdefault(key, len(numbers) + 1)
        tags[f.id] = f"[NAME_{numbers[key]}]"
    return tags
