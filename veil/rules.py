"""Rules detector: fixed patterns plus a small general-purpose language model for names.

Built on a third-party analyzer (see THIRD_PARTY_NOTICES.md). Everything it returns is
tagged source="rules"; library names never leave this module.
"""

from __future__ import annotations

import logging
import re
import threading
from functools import lru_cache

import tldextract
from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, RecognizerRegistry
from presidio_analyzer.nlp_engine import NlpEngineProvider
from presidio_analyzer.predefined_recognizers import EmailRecognizer, UrlRecognizer

from veil.types import Category, Span

# The analyzer logs decision traces at INFO/DEBUG; keep it quiet so nothing about a note is logged.
logging.getLogger("presidio-analyzer").setLevel(logging.ERROR)

# Uses the suffix list bundled with the package: no download, no cache file on disk.
_OFFLINE_TLD = tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None)

# Score a hit needs before it is reported. Context words raise weak pattern scores above it.
MIN_SCORE = 0.3

ENTITY_TO_CATEGORY: dict[str, Category] = {
    "PERSON": Category.NAME,
    "LOCATION": Category.LOCATION,
    "ORGANIZATION": Category.ORGANIZATION,
    "NRP": Category.SENSITIVE_TRAIT,
    "DATE_TIME": Category.DATE,
    "PHONE_NUMBER": Category.PHONE,
    "EMAIL_ADDRESS": Category.EMAIL,
    "URL": Category.URL,
    "IP_ADDRESS": Category.IP,
    "US_SSN": Category.SSN,
    "US_ITIN": Category.OTHER_ID,
    "US_PASSPORT": Category.OTHER_ID,
    "US_DRIVER_LICENSE": Category.LICENSE,
    "MEDICAL_LICENSE": Category.LICENSE,
    "US_BANK_NUMBER": Category.ACCOUNT,
    "CREDIT_CARD": Category.ACCOUNT,
    "IBAN_CODE": Category.ACCOUNT,
    "MAC_ADDRESS": Category.DEVICE,
    "VEIL_MRN": Category.MRN,
    "VEIL_HEALTH_PLAN": Category.HEALTH_PLAN_ID,
    "VEIL_FAX": Category.FAX,
    "VEIL_DOB": Category.DOB,
    "VEIL_AGE": Category.AGE,
    "VEIL_ZIP": Category.POSTCODE,
}

_PHONE = r"(?:\+?1[\s.-]?)?(?:\(\d{3}\)\s?|\d{3}[\s.-])\d{3}[\s.-]\d{4}"
_DATE = r"(?:\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}-\d{2}-\d{2}|[A-Z][a-z]{2,8}\.? \d{1,2},? \d{4}|\d{1,2} [A-Z][a-z]{2,8} \d{4})"

# Keyword-anchored patterns: the keyword sits in a look-behind, so only the value is returned.
_CUSTOM_PATTERNS: list[tuple[str, str, float]] = [
    ("VEIL_MRN", r"(?i:(?<=\b(?:MRN|medical record(?: number| no\.?| #)?)\s?[:#]?\s?))[A-Z]{0,3}-?\d{5,12}\b", 0.95),
    ("VEIL_HEALTH_PLAN", r"(?i:(?<=\b(?:health plan|insurance|member|policy|beneficiary)(?: ID| number| no\.?| #)\s?[:#]?\s?))[A-Z]{0,4}-?\d{3,}(?:-\d{2,})*\b", 0.95),
    ("VEIL_FAX", r"(?i:(?<=\bfax(?: number| no\.?)?\s?[:#]?\s?))" + _PHONE, 0.95),
    ("VEIL_DOB", r"(?i:(?<=\b(?:DOB|D\.O\.B\.|date of birth|born(?: on)?)\s?[:#]?\s?))" + _DATE, 0.95),
    ("VEIL_AGE", r"\b\d{1,3}(?=[- ]?(?:years?|yrs?)[- ]old\b|\s?(?:y/?o|yo)\b)", 0.9),
    ("VEIL_AGE", r"(?i:(?<=\b(?:aged?|age:)\s))\d{1,3}\b", 0.85),
    ("VEIL_ZIP", r"(?<=\b[A-Z]{2},?\s)\d{5}(?:-\d{4})?\b", 0.8),
    ("VEIL_ZIP", r"(?i:(?<=\bzip(?: code)?\s?:?\s?))\d{5}(?:-\d{4})?\b", 0.9),
]


# Hits from these entity types are pattern matches anchored on a keyword or a strict shape.
_KEYWORD_ENTITIES = {e for e, _, _ in _CUSTOM_PATTERNS}
# Hits from the general language model: lower precision, so they yield to keyword patterns.
_NER_ENTITIES = {"PERSON", "LOCATION", "ORGANIZATION", "NRP", "DATE_TIME"}
# Note headers and abbreviations that the general language model tends to tag as names or places.
_NOT_IDENTIFIERS = {
    "dob", "d.o.b.", "mrn", "ssn", "id", "dr", "dr.", "pt", "hpi", "pmh", "ros", "a&p", "plan",
    "assessment", "diagnosis", "patient", "hx", "rx", "sx", "fax", "phone", "email", "zip",
}


class OfflineEmailRecognizer(EmailRecognizer):
    """Email check that validates the domain against the bundled suffix list only."""

    def validate_result(self, pattern_text: str) -> bool:
        return _OFFLINE_TLD(pattern_text).fqdn != ""


class OfflineUrlRecognizer(UrlRecognizer):
    """URL check that validates the host against the bundled suffix list only."""

    def validate_result(self, pattern_text: str) -> bool:
        return _OFFLINE_TLD(pattern_text).suffix != ""


def _nlp_config() -> dict:
    return {
        "nlp_engine_name": "spacy",
        "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}],
        "ner_model_configuration": {
            "model_to_presidio_entity_mapping": {
                "PERSON": "PERSON",
                "PER": "PERSON",
                "GPE": "LOCATION",
                "LOC": "LOCATION",
                "FAC": "LOCATION",
                "ORG": "ORGANIZATION",
                "NORP": "NRP",
                "DATE": "DATE_TIME",
            },
            "labels_to_ignore": [
                "CARDINAL", "ORDINAL", "QUANTITY", "MONEY", "PERCENT", "TIME",
                "LANGUAGE", "LAW", "EVENT", "WORK_OF_ART", "PRODUCT",
            ],
            "low_score_entity_names": [],
        },
    }


_lock = threading.Lock()


@lru_cache(maxsize=1)
def _engine() -> AnalyzerEngine:
    nlp_engine = NlpEngineProvider(nlp_configuration=_nlp_config()).create_engine()
    registry = RecognizerRegistry(supported_languages=["en"])
    registry.load_predefined_recognizers(nlp_engine=nlp_engine, languages=["en"])
    for name in ("EmailRecognizer", "UrlRecognizer"):
        registry.remove_recognizer(name)
    registry.add_recognizer(OfflineEmailRecognizer())
    registry.add_recognizer(OfflineUrlRecognizer())
    by_entity: dict[str, list[Pattern]] = {}
    for entity, regex, score in _CUSTOM_PATTERNS:
        by_entity.setdefault(entity, []).append(Pattern(entity.lower(), regex, score))
    for entity, patterns in by_entity.items():
        registry.add_recognizer(PatternRecognizer(supported_entity=entity, patterns=patterns))
    return AnalyzerEngine(registry=registry, nlp_engine=nlp_engine, supported_languages=["en"])


def detect_rules(text: str) -> list[Span]:
    """Return every identifier the rules find, as character ranges into ``text``."""
    if not text.strip():
        return []
    engine = _engine()
    with _lock:  # the analyzer is not documented as thread-safe
        results = engine.analyze(text=text, language="en", entities=list(ENTITY_TO_CATEGORY))
    hits: list[tuple[int, int, str, float]] = []
    for r in results:
        if r.entity_type not in ENTITY_TO_CATEGORY or r.score < MIN_SCORE:
            continue
        start, end = _trim(text, r.start, r.end)
        if end <= start:
            continue
        if r.entity_type in _NER_ENTITIES:
            start, end = _clean_ner(text, start, end, r.entity_type)
            if end <= start:
                continue
        hits.append((start, end, r.entity_type, r.score))
    # Precedence: keyword-anchored patterns, then other patterns, then language-model guesses.
    # A hit is dropped when it overlaps a hit of a higher tier.
    tiers = [(s, e, _tier(ent)) for s, e, ent, _ in hits]
    spans: set[Span] = set()
    for start, end, entity, score in hits:
        tier = _tier(entity)
        if any(t > tier and s < end and start < e for s, e, t in tiers):
            continue
        spans.add(Span(start, end, ENTITY_TO_CATEGORY[entity], round(min(score, 1.0), 4), "rules"))
    return sorted(spans, key=lambda s: (s.start, s.end, s.category.value))


def _tier(entity: str) -> int:
    if entity in _KEYWORD_ENTITIES:
        return 2
    return 0 if entity in _NER_ENTITIES else 1


_CALENDAR = re.compile(
    r"\d{1,4}[/.-]\d{1,2}|\b(?:1[89]|20)\d{2}\b|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\b",
    re.IGNORECASE,
)
_NAME_PREFIX = re.compile(
    r"^(?:(?:daughter|son|mother|father|wife|husband|partner|sister|brother|patient|pt|nurse|dr|mr|mrs|ms|mx|prof)\.?\s+)+",
    re.IGNORECASE,
)


def _clean_ner(text: str, start: int, end: int, entity: str) -> tuple[int, int]:
    """Filter and tighten a guess from the general language model. Returns an empty range to drop it."""
    value = text[start:end]
    if value.lower() in _NOT_IDENTIFIERS:
        return start, start
    if entity == "DATE_TIME" and not _CALENDAR.search(value):
        return start, start  # durations and frequencies ("6 weeks", "weekly") are not dates
    if entity == "PERSON":
        if any(ch.isdigit() for ch in value):
            return start, start
        prefix = _NAME_PREFIX.match(value)
        if prefix:
            start += prefix.end()
    return start, end


def _trim(text: str, start: int, end: int) -> tuple[int, int]:
    """Drop surrounding whitespace and trailing punctuation the NER step sometimes includes."""
    while start < end and text[start].isspace():
        start += 1
    while end > start and (text[end - 1].isspace() or text[end - 1] in ".,;:"):
        end -= 1
    return start, end
