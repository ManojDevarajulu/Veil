"""Reversible PHI/PII redaction and local restoration helpers for Veil.

Assigns numbered placeholders (``[NAME_1]``, ``[MRN_1]``, ``[PHONE_1]``) per
distinct value within a single note so an LLM reply can be restored locally
without sending the ``token_map`` off the host.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass

from veil.types import Finding


@dataclass(frozen=True)
class ReversibleResult:
    redacted_text: str
    token_map: dict[str, str]
    sha256: str
    counts: dict[str, int]
    needs_review_count: int


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def audit_summary(text: str, findings: list[Finding]) -> dict[str, object]:
    """Return a PHI-free audit record containing only checksums and counts."""
    counts = dict(sorted(Counter(f.category.value for f in findings).items()))
    return {
        "sha256": sha256_hex(text),
        "char_count": len(text),
        "total_findings": len(findings),
        "needs_review_count": sum(1 for f in findings if f.needs_review),
        "counts_by_category": counts,
    }


def redact_reversible(text: str, findings: list[Finding]) -> ReversibleResult:
    """Replace each non-overlapping finding with a deterministic numbered token."""
    ordered = sorted(findings, key=lambda f: f.start)
    for a, b in zip(ordered, ordered[1:]):
        if b.start < a.end:
            raise ValueError("findings overlap")

    seen: dict[tuple[str, str], str] = {}
    per_category: Counter[str] = Counter()
    token_map: dict[str, str] = {}
    replacements: list[tuple[int, int, str]] = []

    for f in ordered:
        raw_value = text[f.start:f.end]
        norm = " ".join(raw_value.casefold().split())
        cat = f.category.value
        key = (cat, norm)
        if key not in seen:
            per_category[cat] += 1
            token = f"[{cat}_{per_category[cat]}]"
            seen[key] = token
            token_map[token] = raw_value
        replacements.append((f.start, f.end, seen[key]))

    out = text
    for start, end, token in reversed(replacements):
        out = out[:start] + token + out[end:]

    counts = dict(sorted(Counter(f.category.value for f in ordered).items()))
    return ReversibleResult(
        redacted_text=out,
        token_map=token_map,
        sha256=sha256_hex(text),
        counts=counts,
        needs_review_count=sum(1 for f in ordered if f.needs_review),
    )


def restore(text: str, token_map: dict[str, str]) -> tuple[str, int]:
    """Restore placeholders in ``text`` using ``token_map`` in a single pass.

    Matches longest tokens first so ``[NAME_10]`` never collides with ``[NAME_1]``,
    and never re-scans substituted values.
    """
    if not text or not token_map:
        return text, 0

    keys = sorted(token_map.keys(), key=len, reverse=True)
    pattern = re.compile("|".join(re.escape(k) for k in keys))
    replaced = 0

    def _sub(match: re.Match[str]) -> str:
        nonlocal replaced
        replaced += 1
        return token_map[match.group(0)]

    return pattern.sub(_sub, text), replaced
