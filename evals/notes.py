"""Made-up clinical notes with identifiers planted at known positions.

Every name, number and address here is invented. The same seed always gives the same notes.
Held-out layouts are only used for the reported score: do not tune the detectors on them.
"""

from __future__ import annotations

import random
import re
from collections.abc import Callable

from veil.types import Category, Span

# Medical terms that contain a surname. They are not identifiers.
DECOYS = ["Parkinson's disease", "Crohn's disease", "Alzheimer's disease", "Hodgkin lymphoma"]

_FIRST = ["Mary", "John", "Harriet", "Zoë", "Amara", "José", "Liam", "Noor", "Priya", "Tomasz", "Grace",
          "Wei", "Chiara", "Kwame", "Ingrid", "Mateo", "Fatima", "Owen", "Mei-Ling", "Aoife"]
_LAST = ["Jones", "Okonkwo", "Lindqvist", "O'Brien-Nguyễn", "García", "Patel", "Kowalski", "Haddad",
         "Müller", "Fraser", "Adeyemi", "Rossi", "Tanaka", "Murphy", "Hale", "Vance", "Castillo"]
_DOCTORS = ["Parkinson", "Parkinson", "Crohn", "Okafor", "Silva", "Whitfield", "Iyer", "Novak", "Bell"]
_STREETS = ["Alder Row", "Maple Street", "Kestrel Avenue", "Harbor Road", "Juniper Lane", "Foundry Way"]
_CITIES = ["Brookfield", "Springfield", "Riverton", "Ashford", "Lakewood", "Millbrook"]
_STATES = ["IL", "NY", "OH", "WA", "TX", "MA"]
_ORGS = ["Lakeside Family Clinic", "Mercy General Hospital", "Northgate Medical Center",
         "Riverside Health Partners", "Acme Logistics", "Birchwood Care Home"]
_JOBS = ["nurse", "teacher", "welder", "accountant", "bus driver", "electrician", "librarian"]
_TRAITS = ["Catholic", "Muslim", "Jewish", "gay", "Hispanic", "vegan activist and socialist"]
_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
           "October", "November", "December"]


def _digits(r: random.Random, n: int) -> str:
    return "".join(str(r.randrange(10)) for _ in range(n))


def _date(r: random.Random, year: int) -> str:
    month, day = r.randrange(1, 13), r.randrange(1, 29)
    return r.choice([
        f"{month:02d}/{day:02d}/{year}",
        f"{year}-{month:02d}-{day:02d}",
        f"{_MONTHS[month - 1]} {day}, {year}",
        f"{day} {_MONTHS[month - 1]} {year}",
    ])


def _phone(r: random.Random) -> str:
    area = r.choice(["212", "312", "415", "617", "206"])
    last = f"01{_digits(r, 2)}"
    return r.choice([f"({area}) 555-{last}", f"{area}-555-{last}", f"{area}.555.{last}"])


def _person(r: random.Random) -> str:
    return f"{r.choice(_FIRST)} {r.choice(_LAST)}"


def _slug(name: str) -> str:
    return re.sub(r"[^a-z]+", ".", name.lower()).strip(".") or "patient"


# placeholder -> (category, value maker)
_MAKERS: dict[str, tuple[Category, Callable[[random.Random], str]]] = {
    "PERSON": (Category.NAME, _person),
    "DOCTOR": (Category.NAME, lambda r: r.choice(_DOCTORS)),
    "STREET": (Category.LOCATION, lambda r: f"{r.randrange(2, 900)} {r.choice(_STREETS)}"),
    "CITY": (Category.LOCATION, lambda r: r.choice(_CITIES)),
    "ZIP": (Category.POSTCODE, lambda r: _digits(r, 5)),
    "ORG": (Category.ORGANIZATION, lambda r: r.choice(_ORGS)),
    "DATE": (Category.DATE, lambda r: _date(r, r.randrange(2019, 2027))),
    "DOB": (Category.DOB, lambda r: _date(r, r.randrange(1925, 2008))),
    "AGE": (Category.AGE, lambda r: str(r.randrange(19, 104))),
    "PHONE": (Category.PHONE, _phone),
    "FAX": (Category.FAX, _phone),
    "EMAIL": (Category.EMAIL, lambda r: f"{_slug(_person(r))}@example.{r.choice(['org', 'com', 'net'])}"),
    "SSN": (Category.SSN, lambda r: f"{r.randrange(100, 600)}-{r.randrange(10, 99)}-{r.randrange(1000, 9999)}"),
    "MRN": (Category.MRN, lambda r: _digits(r, 8)),
    "PLAN": (Category.HEALTH_PLAN_ID, lambda r: f"HP-{_digits(r, 4)}-{_digits(r, 3)}"),
    "ACCOUNT": (Category.ACCOUNT, lambda r: _digits(r, 10)),
    "LICENSE": (Category.LICENSE, lambda r: f"{r.choice('ABCDKM')}{_digits(r, 7)}"),
    "PLATE": (Category.VEHICLE, lambda r: f"{r.choice('ABCDEF')}{r.choice('GHJKLM')}{r.choice('PRSTVW')}-{_digits(r, 4)}"),
    "DEVICE": (Category.DEVICE, lambda r: f"SN-{_digits(r, 3)}{r.choice('XQZ')}{_digits(r, 5)}"),
    "URL": (Category.URL, lambda r: f"https://portal.example.org/p/{_digits(r, 6)}"),
    "IP": (Category.IP, lambda r: f"10.{r.randrange(256)}.{r.randrange(256)}.{r.randrange(1, 255)}"),
    "JOB": (Category.OCCUPATION, lambda r: r.choice(_JOBS)),
    "TRAIT": (Category.SENSITIVE_TRAIT, lambda r: r.choice(_TRAITS)),
}

# {PATIENT} repeats the same person within one note. {DECOY} is a medical term, not an identifier.
_DEV_LAYOUTS: dict[str, str] = {
    "clinic": (
        "Clinic note, {DATE}\n"
        "Patient: {PATIENT}, {AGE} year old {JOB}. DOB: {DOB}. MRN: {MRN}.\n"
        "Address: {STREET}, {CITY}, {STATE} {ZIP}. Phone {PHONE}. Email {EMAIL}.\n"
        "History: {DECOY}, stable. Seen by Dr. {DOCTOR} at {ORG}.\n"
        "{PATIENT} will return on {DATE}."
    ),
    "admission": (
        "ADMISSION\nName: {PATIENT}\nDOB: {DOB}\nSSN {SSN}\nHealth plan ID {PLAN}\n"
        "Account number {ACCOUNT}\nContact: daughter {PERSON}, {PHONE}.\n"
        "Assessment: known {DECOY}. Pacemaker serial {DEVICE}. Religion: {TRAIT}."
    ),
    "referral": (
        "Dear Dr. {DOCTOR},\nThank you for seeing {PATIENT} (MRN {MRN}), aged {AGE}, who works as a {JOB} "
        "for {ORG} in {CITY}. The problem list includes {DECOY}. Please fax your reply to Fax {FAX} "
        "or email {EMAIL}.\nSeen {DATE}."
    ),
    "portal": (
        "Portal message from {PATIENT} on {DATE}: I logged in from {IP} and could not open {URL}. "
        "My license number is {LICENSE} and my car plate is {PLATE}. Ask Dr. {DOCTOR} about my {DECOY}."
    ),
}

_HELD_OUT_LAYOUTS: dict[str, str] = {
    "discharge": (
        "DISCHARGE SUMMARY | {ORG}\nPt {PATIENT} | born {DOB} | chart no. {MRN}\n"
        "Admitted {DATE}, discharged {DATE}.\nDx: {DECOY}. Attending: {DOCTOR}.\n"
        "Lives at {STREET}, {CITY} {ZIP} with partner {PERSON} ({TRAIT}).\n"
        "Insurer member # {PLAN}; billing acct {ACCOUNT}.\nCallback {PHONE}, facsimile {FAX}."
    ),
    "shorthand": (
        "{DATE} f/u {PATIENT} {AGE}yo {JOB}\nc/o tremor; hx {DECOY}\nsocial sec {SSN}; DL {LICENSE}; "
        "device {DEVICE}\nplate {PLATE} - transport needed from {CITY}\nrecords at {URL} (ip {IP})\n"
        "spoke w/ {PERSON} {PHONE} {EMAIL}\ndr {DOCTOR} to review"
    ),
}

_PLACEHOLDER = re.compile(r"\{([A-Z]+)\}")


def layout_names(held_out: bool) -> list[str]:
    return list(_HELD_OUT_LAYOUTS if held_out else _DEV_LAYOUTS)


def _render(template: str, r: random.Random) -> tuple[str, list[tuple[Span, str]]]:
    patient = _person(r)
    parts: list[str] = []
    items: list[tuple[Span, str]] = []
    length = 0
    last = 0

    def emit(piece: str) -> None:
        nonlocal length
        parts.append(piece)
        length += len(piece)

    for m in _PLACEHOLDER.finditer(template):
        emit(template[last:m.start()])
        last = m.end()
        key = m.group(1)
        if key == "DECOY":
            emit(r.choice([DECOYS[0], DECOYS[0], *DECOYS[1:]]))
        elif key == "STATE":
            emit(r.choice(_STATES))  # states are allowed by both rule sets' detectors
        else:
            category, make = (Category.NAME, lambda _: patient) if key == "PATIENT" else _MAKERS[key]
            value = make(r)
            items.append((Span(length, length + len(value), category, 1.0, "rules"), value))
            emit(value)
    emit(template[last:])
    return "".join(parts), items


def planted_with_layout(seed: int, n: int, held_out: bool) -> list[tuple[str, str, list[tuple[Span, str]]]]:
    """(layout name, note text, [(span, value)]) for ``n`` notes, cycling through the layouts."""
    r = random.Random(f"veil-{seed}-{held_out}")
    layouts = _HELD_OUT_LAYOUTS if held_out else _DEV_LAYOUTS
    names = list(layouts)
    out = []
    for i in range(n):
        name = names[i % len(names)]
        out.append((name, *_render(layouts[name], r)))
    return out


def planted(seed: int, n: int, held_out: bool) -> list[tuple[str, list[tuple[Span, str]]]]:
    return [(text, items) for _, text, items in planted_with_layout(seed, n, held_out)]


def generate(seed: int, n: int, held_out: bool) -> list[tuple[str, list[Span]]]:
    return [(text, [span for span, _ in items]) for text, items in planted(seed, n, held_out)]
