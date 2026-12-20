"""Shared value types: what detectors return and what the review step sees."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Literal

Source = Literal["rules", "model"]
SOURCES: tuple[str, ...] = ("rules", "model")


class Category(str, Enum):
    NAME = "NAME"
    LOCATION = "LOCATION"
    ORGANIZATION = "ORGANIZATION"
    DATE = "DATE"
    DOB = "DOB"
    AGE = "AGE"
    PHONE = "PHONE"
    FAX = "FAX"
    EMAIL = "EMAIL"
    SSN = "SSN"
    MRN = "MRN"
    HEALTH_PLAN_ID = "HEALTH_PLAN_ID"
    ACCOUNT = "ACCOUNT"
    LICENSE = "LICENSE"
    VEHICLE = "VEHICLE"
    DEVICE = "DEVICE"
    URL = "URL"
    IP = "IP"
    BIOMETRIC = "BIOMETRIC"
    POSTCODE = "POSTCODE"
    OTHER_ID = "OTHER_ID"
    OCCUPATION = "OCCUPATION"
    SENSITIVE_TRAIT = "SENSITIVE_TRAIT"


def _check_range(start: int, end: int) -> None:
    if start < 0 or end <= start:
        raise ValueError(f"invalid range {start}-{end}")


@dataclass(frozen=True)
class Span:
    """One detector hit: a character range of the note and what kind it is."""

    start: int
    end: int
    category: Category
    score: float
    source: Source

    def __post_init__(self) -> None:
        _check_range(self.start, self.end)
        if self.source not in SOURCES:
            raise ValueError(f"unknown source {self.source!r}")
        if not 0.0 <= self.score <= 1.0:
            raise ValueError(f"score out of range: {self.score}")


@dataclass(frozen=True)
class Finding:
    """A merged, non-overlapping range that the rule set will rewrite."""

    id: str
    start: int
    end: int
    category: Category
    needs_review: bool
    reason: str
    sources: tuple[str, ...]

    def __post_init__(self) -> None:
        _check_range(self.start, self.end)
        if self.id != f"{self.start}-{self.end}":
            raise ValueError("id must be '<start>-<end>'")

    @classmethod
    def make(
        cls,
        start: int,
        end: int,
        category: Category,
        *,
        needs_review: bool,
        reason: str,
        sources: tuple[str, ...],
    ) -> "Finding":
        return cls(f"{start}-{end}", start, end, category, needs_review, reason, sources)
