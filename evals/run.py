"""Compare four detectors on made-up notes: simple patterns, rules, model, combined.

``python -m evals.run`` replays model predictions recorded earlier, so it needs no model.
``python -m evals.run --record`` runs the real model once and rewrites the recording.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from evals.notes import generate
from veil.combine import combine
from veil.model import MODEL_ID, MODEL_REVISION, detect_model
from veil.rules import detect_rules
from veil.types import Category, Span

SEED = 20261220
NOTES_PER_SET = 200
RECORDING = Path(__file__).with_name("recorded_predictions.json")
SYSTEMS = ["simple patterns", "rules", "model", "combined"]
EU_ONLY = {Category.OCCUPATION, Category.SENSITIVE_TRAIT}

_SIMPLE = [
    (Category.EMAIL, r"[\w.+-]+@[\w-]+\.[\w.]+\w"),
    (Category.URL, r"https?://\S+"),
    (Category.IP, r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    (Category.SSN, r"\b\d{3}-\d{2}-\d{4}\b"),
    (Category.PHONE, r"\(?\b\d{3}\)?[ .-]?\d{3}[ .-]\d{4}\b"),
    (Category.DATE, r"\b(?:\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2})\b"),
    (Category.OTHER_ID, r"\b\d{5,}\b"),
]


def detect_simple(text: str) -> list[Span]:
    return [Span(m.start(), m.end(), cat, 1.0, "rules") for cat, rx in _SIMPLE for m in re.finditer(rx, text)]


def score(truth: list[list], found: list[list]) -> dict:
    """Recall and precision per category, and the share of notes where anything leaked.

    ``truth`` and ``found`` hold one list per note of objects with start, end, category.
    A planted identifier is caught only if every letter and digit of it is covered.
    A find is correct if it overlaps a planted identifier. Recall is grouped by the planted
    kind, precision by the found kind; coverage counts whatever kind was assigned.
    """
    caught: dict[str, list[int]] = {}
    right: dict[str, list[int]] = {}
    leaking = 0
    for planted_spans, found_spans in zip(truth, found, strict=True):
        covered = {i for f in found_spans for i in range(f.start, f.end)}
        leaked = False
        for t in planted_spans:
            ok = _fully_covered(t, covered)
            leaked |= not ok
            tally = caught.setdefault(t.category.value, [0, 0])
            tally[0] += ok
            tally[1] += 1
        for f in found_spans:
            tally = right.setdefault(f.category.value, [0, 0])
            tally[0] += any(f.start < t.end and t.start < f.end for t in planted_spans)
            tally[1] += 1
        leaking += leaked
    total = sum(n for _, n in caught.values())
    finds = sum(n for _, n in right.values())
    return {
        "recall": {k: ok / n for k, (ok, n) in caught.items()},
        "precision": {k: ok / n for k, (ok, n) in right.items()},
        "notes_with_leak": leaking / len(truth) if truth else 0.0,
        "overall_recall": sum(ok for ok, _ in caught.values()) / total if total else 1.0,
        "overall_precision": sum(ok for ok, _ in right.values()) / finds if finds else 1.0,
    }


def _fully_covered(t: Span, covered: set[int]) -> bool:
    text = getattr(t, "note", None)
    if text is None:
        return all(i in covered for i in range(t.start, t.end))
    return all(i in covered for i in range(t.start, t.end) if text[i].isalnum())


@dataclass(frozen=True)
class Truth:
    """A planted span that remembers its note, so gaps at spaces or punctuation do not count as leaks."""

    start: int
    end: int
    category: Category
    note: str


def _key(chunk: str) -> str:
    return hashlib.sha256(chunk.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Hit:
    label: str
    start: int
    end: int
    confidence: float


def replay(recorded: dict):
    def predict(chunk: str) -> list[Hit]:
        try:
            return [Hit(*row) for row in recorded[_key(chunk)]]
        except KeyError:
            raise SystemExit("No recording for a note. Run `python -m evals.run --record` with the model.") from None

    return predict


def recorder(recorded: dict):
    from veil.model import _default_predict

    def predict(chunk: str) -> list[Hit]:
        hits = [Hit(h.label, int(h.start), int(h.end), float(h.confidence)) for h in _default_predict(chunk)]
        recorded[_key(chunk)] = [[h.label, h.start, h.end, round(h.confidence, 6)] for h in hits]
        return hits

    return predict


def evaluate(notes: list[tuple[str, list[Span]]], predict) -> tuple[dict[str, list], dict[str, int]]:
    """Run all four systems over the notes. Returns finds per system and the review count."""
    found: dict[str, list] = {name: [] for name in SYSTEMS}
    review = 0
    for text, _ in notes:
        rules = detect_rules(text)
        model = detect_model(text, predict=predict)
        merged = combine(text, rules, model)
        review += sum(f.needs_review for f in merged)
        found["simple patterns"].append(detect_simple(text))
        found["rules"].append(rules)
        found["model"].append(model)
        found["combined"].append(merged)
    return found, {"review": review}


def eponym_check(notes: list[tuple[str, list[Span]]], found: list[list]) -> tuple[float, float]:
    """(share of "Parkinson's disease" left alone, share of "Dr. Parkinson" covered)."""
    disease, doctor = [0, 0], [0, 0]
    for (text, _), spans in zip(notes, found, strict=True):
        covered = {i for f in spans for i in range(f.start, f.end)}
        for m in re.finditer("Parkinson's disease", text):
            disease[0] += not any(i in covered for i in range(m.start(), m.start() + len("Parkinson")))
            disease[1] += 1
        for m in re.finditer(r"(?i)\bdr\.? (Parkinson)\b|Attending: (Parkinson)\b", text):
            group = 1 if m.group(1) else 2
            doctor[0] += all(i in covered for i in range(*m.span(group)))
            doctor[1] += 1
    return disease[0] / max(disease[1], 1), doctor[0] / max(doctor[1], 1)


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value * 100:.1f}%"


def _row(label: str, cells: list[str]) -> str:
    return f"{label:<34}" + "".join(f"{c:>17}" for c in cells)


def report(title: str, notes, found: dict[str, list], review: int) -> None:
    truth = [[Truth(s.start, s.end, s.category, text) for s in spans] for text, spans in notes]
    us_truth = [[t for t in spans if t.category not in EU_ONLY] for spans in truth]
    results = {name: score(truth, found[name]) for name in SYSTEMS}
    us = {name: score(us_truth, found[name]) for name in SYSTEMS}
    eponyms = {name: eponym_check(notes, found[name]) for name in SYSTEMS}

    print(f"\n== {title}: {len(notes)} made-up notes, {sum(map(len, truth))} planted identifiers ==")
    print(_row("", SYSTEMS))
    print(_row("Notes with a leak, all kinds", [_pct(results[s]["notes_with_leak"]) for s in SYSTEMS]))
    print(_row("Notes with a leak, US kinds", [_pct(us[s]["notes_with_leak"]) for s in SYSTEMS]))
    print(_row("Recall, all identifiers", [_pct(results[s]["overall_recall"]) for s in SYSTEMS]))
    print(_row("Recall, US kinds", [_pct(us[s]["overall_recall"]) for s in SYSTEMS]))
    print(_row("Precision, all finds", [_pct(results[s]["overall_precision"]) for s in SYSTEMS]))
    print(_row("\"Parkinson's disease\" left alone", [_pct(eponyms[s][0]) for s in SYSTEMS]))
    print(_row("\"Dr. Parkinson\" covered", [_pct(eponyms[s][1]) for s in SYSTEMS]))
    print(f"Review items per note (combined): {review / len(notes):.2f}")
    for metric in ("recall", "precision"):
        print(f"\n{metric.capitalize()} by category")
        print(_row("", SYSTEMS))
        for category in Category:
            cells = [results[s][metric].get(category.value) for s in SYSTEMS]
            if any(c is not None for c in cells):
                print(_row(category.value, [_pct(c) for c in cells]))


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    record = argv == ["--record"]
    if argv and not record:
        print("usage: python -m evals.run [--record]", file=sys.stderr)
        return 2
    if record:
        recorded: dict = {}
        predict = recorder(recorded)
    else:
        data = json.loads(RECORDING.read_text(encoding="utf-8"))
        if data["revision"] != MODEL_REVISION:
            raise SystemExit("The recording is from a different model revision. Re-record it.")
        predict = replay(data["predictions"])

    for title, held_out in (("Development layouts", False), ("Held-out layouts (headline)", True)):
        notes = generate(SEED, NOTES_PER_SET, held_out)
        found, extra = evaluate(notes, predict)
        report(title, notes, found, extra["review"])

    print("\nMade-up notes are easier than real ones: expect worse results on real text.")
    if record:
        payload = {"model": MODEL_ID, "revision": MODEL_REVISION, "seed": SEED, "predictions": recorded}
        RECORDING.write_text(json.dumps(payload, separators=(",", ":"), sort_keys=True), encoding="utf-8")
        print(f"Recorded {len(recorded)} predictions to {RECORDING.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
