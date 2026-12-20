"""Model detector: a small clinical token-classification model, run locally on the CPU.

Built on a third-party library and model (see THIRD_PARTY_NOTICES.md). Everything it
returns is tagged source="model"; library names never leave this module.

The model is loaded only from the local cache, with outbound sockets blocked while it
runs. Download it once with ``python -m veil.model download``.
"""

from __future__ import annotations

import logging
import re
import sys
import threading
from collections.abc import Callable, Iterator
from functools import lru_cache
from typing import Any

from veil.types import Category, Span

MODEL_ID = "OpenMed/OpenMed-PII-ClinicalE5-Small-33M-v1"
MODEL_REVISION = "2ea947130eb28d610ceb96472af0b694fce9c344"

CHUNK_CHARS = 1000
OVERLAP_CHARS = 200
# Hits below this are not reported at all; the combiner sends 0.80 and below to review.
MIN_CONFIDENCE = 0.5

LABELS: dict[str, Category] = {
    "first_name": Category.NAME,
    "last_name": Category.NAME,
    "user_name": Category.OTHER_ID,
    "street_address": Category.LOCATION,
    "city": Category.LOCATION,
    "county": Category.LOCATION,
    "coordinate": Category.LOCATION,
    "postcode": Category.POSTCODE,
    "company_name": Category.ORGANIZATION,
    "date": Category.DATE,
    "date_time": Category.DATE,
    "time": Category.DATE,
    "date_of_birth": Category.DOB,
    "age": Category.AGE,
    "phone_number": Category.PHONE,
    "fax_number": Category.FAX,
    "email": Category.EMAIL,
    "ssn": Category.SSN,
    "medical_record_number": Category.MRN,
    "health_plan_beneficiary_number": Category.HEALTH_PLAN_ID,
    "account_number": Category.ACCOUNT,
    "bank_routing_number": Category.ACCOUNT,
    "credit_debit_card": Category.ACCOUNT,
    "cvv": Category.ACCOUNT,
    "swift_bic": Category.ACCOUNT,
    "customer_id": Category.ACCOUNT,
    "certificate_license_number": Category.LICENSE,
    "license_plate": Category.VEHICLE,
    "vehicle_identifier": Category.VEHICLE,
    "device_identifier": Category.DEVICE,
    "mac_address": Category.DEVICE,
    "url": Category.URL,
    "ipv4": Category.IP,
    "ipv6": Category.IP,
    "biometric_identifier": Category.BIOMETRIC,
    "employee_id": Category.OTHER_ID,
    "tax_id": Category.OTHER_ID,
    "unique_id": Category.OTHER_ID,
    "api_key": Category.OTHER_ID,
    "password": Category.OTHER_ID,
    "pin": Category.OTHER_ID,
    "http_cookie": Category.OTHER_ID,
    "occupation": Category.OCCUPATION,
    "race_ethnicity": Category.SENSITIVE_TRAIT,
    "religious_belief": Category.SENSITIVE_TRAIT,
    "sexuality": Category.SENSITIVE_TRAIT,
    "political_view": Category.SENSITIVE_TRAIT,
}

# Not identifiers under either rule set (states and countries are allowed by Safe Harbor).
IGNORED_LABELS: set[str] = {
    "blood_type", "country", "state", "gender", "language", "education_level", "employment_status",
}

Predict = Callable[[str], list]

_WS = re.compile(r"\s")
# Characters that may sit between two parts of one name or address ("Mary Jones", "O'Brien-Nguyen").
_JOINERS = re.compile(r"[ '\u2019-]{1,2}")


class ModelNotAvailable(RuntimeError):
    """The pinned model is not in the local cache."""


def detect_model(text: str, predict: Predict | None = None) -> list[Span]:
    """Return the model's identifiers as character ranges into ``text``.

    ``predict`` takes one chunk and returns objects with ``.label``, ``.start``, ``.end``
    and ``.confidence`` relative to that chunk. It defaults to the pinned local model.
    """
    if not text.strip():
        return []
    predict = predict or _default_predict
    found: set[Span] = set()
    for offset, chunk in _chunks(text):
        for hit in predict(chunk):
            category = LABELS.get(_bare_label(hit.label))
            if category is None or hit.confidence < MIN_CONFIDENCE:
                continue
            start, end = int(hit.start), int(hit.end)
            if not 0 <= start < end <= len(chunk):
                continue
            start, end = _trim(chunk, start, end)
            if end > start:
                score = round(min(max(float(hit.confidence), 0.0), 1.0), 4)
                found.add(Span(offset + start, offset + end, category, score, "model"))
    return _join_parts(text, _drop_contained(found))


def _bare_label(label: str) -> str:
    label = label.lower()
    return label[2:] if label[:2] in ("b-", "i-") else label


def _chunks(text: str) -> Iterator[tuple[int, str]]:
    """Yield (offset, chunk) pieces of at most CHUNK_CHARS, overlapping by about OVERLAP_CHARS.

    Cuts fall on whitespace where possible, so a word is never split between chunks.
    """
    n = len(text)
    start = 0
    while True:
        end = min(start + CHUNK_CHARS, n)
        if end < n:
            last_ws = max((m.start() for m in _WS.finditer(text, start + CHUNK_CHARS // 2, end)), default=-1)
            if last_ws > start:
                end = last_ws
        yield start, text[start:end]
        if end >= n:
            return
        next_start = end - OVERLAP_CHARS
        ws = _WS.search(text, next_start, end)
        next_start = ws.end() if ws else end
        start = next_start if next_start > start else end


def _trim(chunk: str, start: int, end: int) -> tuple[int, int]:
    while start < end and (chunk[start].isspace() or chunk[start] in ",;:"):
        start += 1
    while end > start and (chunk[end - 1].isspace() or chunk[end - 1] in ".,;:"):
        end -= 1
    return start, end


def _drop_contained(spans: set[Span]) -> list[Span]:
    """Remove a span that lies inside another of the same kind (a piece cut by a chunk edge)."""
    ordered = sorted(spans, key=lambda s: (s.start, -s.end))
    kept: list[Span] = []
    for s in ordered:
        if any(k.category == s.category and k.start <= s.start and s.end <= k.end and k != s for k in kept):
            continue
        kept.append(s)
    return kept


def _join_parts(text: str, spans: list[Span]) -> list[Span]:
    """Join neighbouring spans of the same kind, e.g. a first name and a last name."""
    out: list[Span] = []
    for s in sorted(spans, key=lambda s: (s.start, s.end)):
        prev = out[-1] if out else None
        if (
            prev is not None
            and prev.category == s.category
            and s.start >= prev.end
            and (s.start == prev.end or _JOINERS.fullmatch(text[prev.end:s.start]))
        ):
            out[-1] = Span(prev.start, max(prev.end, s.end), s.category, min(prev.score, s.score), "model")
        else:
            out.append(s)
    return out


# --- The real model -------------------------------------------------------------------

_lock = threading.Lock()


def local_model_path() -> str:
    """Path of the pinned model in the local cache. Never touches the network."""
    from huggingface_hub import snapshot_download
    from huggingface_hub.errors import LocalEntryNotFoundError

    try:
        return snapshot_download(MODEL_ID, revision=MODEL_REVISION, local_files_only=True)
    except (LocalEntryNotFoundError, FileNotFoundError, OSError) as exc:
        raise ModelNotAvailable(
            "The model is not in the local cache. Run `python -m veil.model download` once."
        ) from exc


@lru_cache(maxsize=1)
def _runtime() -> tuple[Any, Any, str, Any]:
    import openmed

    # Library logs at INFO by default; nothing it logs should include a note.
    for name in ("openmed", "transformers", "huggingface_hub"):
        logging.getLogger(name).setLevel(logging.ERROR)
    config = openmed.OpenMedConfig(local_only=True, log_level="ERROR", device="cpu")
    # One shared loader keeps the warmed pipeline; without it every call reloads the weights.
    loader = openmed.ModelLoader(config)
    return openmed, config, local_model_path(), loader


def _default_predict(chunk: str) -> list:
    openmed, config, path, loader = _runtime()
    with _lock, openmed.network_blocked_if_offline(config):
        result = openmed.extract_pii(
            chunk, model_name=path, config=config, confidence_threshold=MIN_CONFIDENCE, loader=loader
        )
    return list(result.entities)


def download() -> str:
    """Fetch the pinned model revision into the local cache (the only network use)."""
    from huggingface_hub import snapshot_download

    return snapshot_download(MODEL_ID, revision=MODEL_REVISION)


if __name__ == "__main__":
    if sys.argv[1:] == ["download"]:
        print(download())
    else:
        print("usage: python -m veil.model download", file=sys.stderr)
        sys.exit(2)
