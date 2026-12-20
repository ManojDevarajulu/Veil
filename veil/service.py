"""The de-identification pipeline, free of any web code: detect, combine, rewrite."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from veil.combine import combine
from veil.policy import LABELS, apply
from veil.types import Category, Finding, Span

Detector = Callable[[str], list[Span]]

REASON_ADDED = "Marked by the reviewer"


class Undecided(Exception):
    """Export was asked for while at least one review item has no decision."""

    def __init__(self, ids: list[str]):
        super().__init__(f"{len(ids)} review item(s) undecided")
        self.ids = ids


class InvalidAddition(ValueError):
    """A reviewer-added range does not fit inside the note."""


@dataclass(frozen=True)
class Added:
    start: int
    end: int
    category: Category


@dataclass(frozen=True)
class Result:
    findings: list[Finding]
    output: str
    label: str


class Pipeline:
    def __init__(self, rules: Detector, model: Detector, today: Callable[[], date] = date.today):
        self._rules = rules
        self._model = model
        self._today = today

    def find(self, text: str) -> list[Finding]:
        if not text.strip():
            return []
        return combine(text, self._rules(text), self._model(text))

    def redact(self, text: str, profile: str) -> Result:
        findings = self.find(text)
        return Result(findings, apply(text, findings, profile, self._today()), LABELS[profile])

    def export(self, text: str, profile: str, decisions: dict[str, str], added: list[Added]) -> Result:
        """Recompute the findings, require a decision for every review item, then rewrite."""
        findings = self.find(text)
        undecided = [f.id for f in findings if f.needs_review and decisions.get(f.id) not in ("remove", "keep")]
        if undecided:
            raise Undecided(undecided)
        kept = [f for f in findings if not (f.needs_review and decisions[f.id] == "keep")]
        final = _with_additions(text, kept, added)
        # A person asked for these to go, so no rule set may leave them as written.
        forced = frozenset(f.id for f in final if f.needs_review or "reviewer" in f.sources)
        return Result(final, apply(text, final, profile, self._today(), forced), LABELS[profile])


def _with_additions(text: str, findings: list[Finding], added: list[Added]) -> list[Finding]:
    """Add reviewer-marked ranges; one that overlaps findings absorbs them into a wider range."""
    current = list(findings)
    for a in sorted(added, key=lambda a: a.start):
        if not 0 <= a.start < a.end <= len(text):
            raise InvalidAddition("added range is outside the note")
        overlapping = [f for f in current if f.start < a.end and a.start < f.end]
        start = min([a.start, *(f.start for f in overlapping)])
        end = max([a.end, *(f.end for f in overlapping)])
        current = [f for f in current if f not in overlapping]
        current.append(
            Finding.make(start, end, a.category, needs_review=False, reason=REASON_ADDED, sources=("reviewer",))
        )
    return sorted(current, key=lambda f: f.start)
