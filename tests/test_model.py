import re
from dataclasses import dataclass

import pytest

from veil.model import IGNORED_LABELS, LABELS, detect_model
from veil.types import Category

# Entity labels from config.json of OpenMed/OpenMed-PII-ClinicalE5-Small-33M-v1
# at revision 2ea947130eb28d610ceb96472af0b694fce9c344 (B-/I- prefixes removed).
MODEL_LABELS = [
    "account_number", "age", "api_key", "bank_routing_number", "biometric_identifier",
    "blood_type", "certificate_license_number", "city", "company_name", "coordinate",
    "country", "county", "credit_debit_card", "customer_id", "cvv", "date", "date_of_birth",
    "date_time", "device_identifier", "education_level", "email", "employee_id",
    "employment_status", "fax_number", "first_name", "gender", "health_plan_beneficiary_number",
    "http_cookie", "ipv4", "ipv6", "language", "last_name", "license_plate", "mac_address",
    "medical_record_number", "occupation", "password", "phone_number", "pin", "political_view",
    "postcode", "race_ethnicity", "religious_belief", "sexuality", "ssn", "state",
    "street_address", "swift_bic", "tax_id", "time", "unique_id", "url", "user_name",
    "vehicle_identifier",
]


@dataclass
class Hit:
    label: str
    start: int
    end: int
    confidence: float


def fake_find(word, label, confidence=0.95):
    def predict(chunk):
        return [Hit(label, m.start(), m.end(), confidence) for m in re.finditer(re.escape(word), chunk)]
    return predict


def test_long_note_keeps_positions():
    text = "word " * 2000 + "Zoë O'Brien-Nguyễn 🙂"
    spans = detect_model(text, predict=fake_find("Zoë O'Brien-Nguyễn", "first_name"))
    assert [text[s.start:s.end] for s in spans] == ["Zoë O'Brien-Nguyễn"]


def test_every_model_label_is_decided():
    assert set(MODEL_LABELS) <= set(LABELS) | IGNORED_LABELS


def test_name_in_overlap_is_reported_once():
    text = ("x " * 450) + "Mary Jones " + ("y " * 450) + "Mary Jones"
    spans = detect_model(text, predict=fake_find("Mary Jones", "first_name"))
    assert [text[s.start:s.end] for s in spans] == ["Mary Jones", "Mary Jones"]
    assert spans[0].start != spans[1].start


def test_ignored_labels_are_dropped_and_sources_are_model():
    text = "female, blood type O+, Mary"
    def predict(chunk):
        return [Hit("gender", 0, 6, 0.9), Hit("blood_type", 19, 21, 0.9), Hit("first_name", 23, 27, 0.9)]
    spans = detect_model(text, predict=predict)
    assert [(text[s.start:s.end], s.category, s.source) for s in spans] == [("Mary", Category.NAME, "model")]


def test_empty_text_never_calls_the_model():
    def predict(chunk):
        raise AssertionError("called")
    assert detect_model("", predict=predict) == []
    assert detect_model("  \r\n", predict=predict) == []


@pytest.mark.model
def test_real_model_finds_a_name():
    text = "Patient Mary Jones was seen."
    found = [text[s.start:s.end] for s in detect_model(text) if s.category == Category.NAME]
    assert found == ["Mary Jones"]


@pytest.mark.model
def test_real_model_positions_survive_crlf_and_emoji():
    text = "Seen today 🙂\r\nPatient Zoë Okafor-Smith, phone 212-555-0147.\r\n"
    spans = detect_model(text)
    values = {text[s.start:s.end] for s in spans}
    assert "212-555-0147" in values
    assert any("Okafor" in v for v in values)


@pytest.mark.model
def test_real_model_is_loaded_once(monkeypatch):
    import transformers.modeling_utils as modeling

    detect_model("Patient Mary Jones was seen.")  # warm-up load
    loads = []
    real = modeling.PreTrainedModel.from_pretrained.__func__

    def counting(cls, *args, **kwargs):
        loads.append(1)
        return real(cls, *args, **kwargs)

    monkeypatch.setattr(modeling.PreTrainedModel, "from_pretrained", classmethod(counting))
    for _ in range(3):
        detect_model("Patient Ann Lee was seen on 03/04/2026.")
    assert loads == []
