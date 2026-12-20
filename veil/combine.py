"""Combine the two detectors into one list of findings and decide which ones a person must check.

Anything either detector found is covered. A finding goes to review when:
- only the model found it, with a score under REVIEW_THRESHOLD;
- the two detectors found it but disagree on the kind;
- it is a number of 5 or more digits that neither detector matched.
REVIEW_THRESHOLD (0.80) is a starting choice, not a calibrated guarantee.
"""

from __future__ import annotations

import re

from veil.types import Category, Finding, Span

REVIEW_THRESHOLD = 0.80
# Kinds that a rule set may leave in the text. They never win over another kind for the same range.
_MAY_STAY = {Category.OCCUPATION, Category.SENSITIVE_TRAIT, Category.AGE}
MIN_UNMATCHED_DIGITS = 5

REASON_LOW_CONFIDENCE = "Only the model found this, with low confidence"
REASON_DISAGREEMENT = "The rules and the model disagree on what kind of identifier this is"
REASON_UNMATCHED_NUMBER = "Long number that matched no known identifier pattern"

# A run of digits, optionally joined by hyphens (e.g. 908172, 4471-22093).
_NUMBER = re.compile(r"(?<![\w-])\d(?:[\d-]*\d)?(?![\w-])")


def combine(text: str, rules: list[Span], model: list[Span]) -> list[Finding]:
    """Merge overlapping spans from both detectors into sorted, non-overlapping findings."""
    findings = [_decide(group) for group in _overlap_groups([*rules, *model])]
    covered = [(f.start, f.end) for f in findings]
    for m in _NUMBER.finditer(text):
        digits = sum(ch.isdigit() for ch in m.group())
        if digits < MIN_UNMATCHED_DIGITS:
            continue
        if any(s < m.end() and m.start() < e for s, e in covered):
            continue
        findings.append(
            Finding.make(
                m.start(), m.end(), Category.OTHER_ID,
                needs_review=True, reason=REASON_UNMATCHED_NUMBER, sources=(),
            )
        )
    return sorted(findings, key=lambda f: f.start)


def _overlap_groups(spans: list[Span]) -> list[list[Span]]:
    groups: list[list[Span]] = []
    end = -1
    for span in sorted(spans, key=lambda s: (s.start, s.end)):
        if groups and span.start < end:
            groups[-1].append(span)
            end = max(end, span.end)
        else:
            groups.append([span])
            end = span.end
    return groups


def _decide(group: list[Span]) -> Finding:
    start = min(s.start for s in group)
    end = max(s.end for s in group)
    rules = [s for s in group if s.source == "rules"]
    model = [s for s in group if s.source == "model"]
    sources = tuple(src for src in ("rules", "model") if any(s.source == src for s in group))

    if rules:
        category = max(rules, key=lambda s: s.score).category
    else:
        category = max(model, key=lambda s: s.score).category

    disagree = bool(rules and model) and category not in {s.category for s in model}
    if category in _MAY_STAY:
        others = [s for s in (rules + model) if s.category not in _MAY_STAY]
        if others:
            category = others[0].category

    reason = ""
    if not rules and max(s.score for s in model) < REVIEW_THRESHOLD:
        reason = REASON_LOW_CONFIDENCE
    elif disagree:
        reason = REASON_DISAGREEMENT
    return Finding.make(start, end, category, needs_review=bool(reason), reason=reason, sources=sources)
