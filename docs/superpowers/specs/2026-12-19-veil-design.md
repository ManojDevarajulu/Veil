# Veil: design

Date: 2026-12-19. Status: draft, waiting for approval. The name "Veil" is a working title.

## Why
A portfolio project for healthcare AI companies in the US and Europe. It should show that identifier removal can be measured, reviewed by a person and run without patient text leaving the machine.

## What a user does
1. Pastes a note and picks a rule set: **US (HIPAA Safe Harbor)** or **EU (GDPR)**.
2. Sees the original beside the safe copy, with doubtful items listed.
3. Removes or keeps each doubtful item, and marks anything that was missed.
4. Exports the safe copy. Export is blocked while any doubtful item is undecided.

## Goals
- Run locally, store nothing, log no note text.
- Report how many identifiers slip through, per category.
- Make a person decide the doubtful cases.

## Not doing (first version)
Scans, images, PDFs, audio; German and other languages (next version); reversible pseudonyms; user accounts; a public hosted demo.

## Would count as failure
- Claiming "HIPAA compliant", "GDPR compliant" or "anonymous".
- Note text reaching any outside service.
- A score shown without saying it comes from made-up notes.

## Legal basis (check against the primary texts before publishing any claim)

### US: HIPAA Safe Harbor, 45 CFR 164.514(b)(2)
[HHS guidance](https://www.hhs.gov/hipaa/for-professionals/special-topics/de-identification/index.html). Safe Harbor removes 18 identifier types, and the organisation must also have no actual knowledge that the rest could identify the person.

| Identifier | Handling |
|---|---|
| Names, including relatives and employers; organisation names | Removed |
| Places smaller than a state | Removed. All ZIP codes are removed (stricter than the rule, which allows some 3-digit prefixes) |
| Dates linked to a person; ages over 89 | Dates reduced to the year. Ages over 89 become "90+". A birth year that shows an age over 89 is removed |
| Phone, fax, email | Removed |
| Social security, medical record, health plan, account, licence numbers | Removed |
| Vehicle and device identifiers, web addresses, IP addresses, biometric identifiers | Removed |
| Full-face photos | Not handled: text only |
| Any other unique number or code | Unmatched number-like strings are sent to review |

### EU: GDPR
GDPR has no fixed list, and health data is a special category (Art. 9). The EDPB's [draft anonymisation guidelines 02/2026](https://www.edpb.europa.eu/system/files/2026-07/edpb_guidelines_202602_anonymisation_v1_en_0.pdf) judge anonymity by who could realistically identify the person. Automatic removal from free text cannot show that, so the EU output is labelled **"de-identified, still treat as personal data"**.

The EU rule set removes everything above, and also occupation, and race, religion, sexuality and political views. Ages become 10-year bands. Dates become the year. Repeated people get numbered tags ([NAME_1]) within one note. No key is saved.

## Approaches considered
- **A. Fixed rules plus a medical language model, with our own policy, review and measurement (chosen).** Strong result in reasonable time. The detectors are third-party.
- B. A screen over one existing detector. Fastest, shows little of our own work.
- C. Train our own detector. Strongest machine-learning signal, much longer, may not beat existing models.

## How it works
note → two detectors (rules, model) → combine → rule set → review → export

- **Rules:** Presidio (MIT) plus our own patterns for medical record and health plan numbers.
- **Model:** `OpenMed/OpenMed-PII-ClinicalE5-Small-33M-v1` (Apache-2.0), revision `2ea947130eb28d610ceb96472af0b694fce9c344`, run through the `openmed` library. Small enough for a laptop.
- **Combine:** anything either detector finds is covered. It goes to review if only the model found it with a score under 0.80, if the two disagree on the kind, or if a number of 5 or more digits matched nothing. 0.80 is a starting choice, not a calibrated guarantee.
- **Web app:** one local page and a small server, bound to 127.0.0.1.

## Third-party components: what is shown where
The screen, the server's replies and the project pitch call the detectors "rules" and "model" and do not name the libraries. The repository keeps `THIRD_PARTY_NOTICES.md`, because the MIT and Apache-2.0 licences require their notices to travel with distributed copies. The dependency file also names them, so this hides nothing from someone reading the code. Before publishing, decide whether to add the "Built On" section your portfolio rules ask for.

## Measuring it
- Made-up notes with identifiers planted at known positions, from a fixed random seed. Some note layouts are held back and used only for the final score.
- Per category: recall (share caught) and precision. Per note: share with at least one leak.
- Compared: simple patterns, rules only, model only, combined.
- Limitation to state: made-up notes are easier than real ones, so real-world results will likely be worse.

## Constraints
Python 3.13 on Windows; must also pass on Linux. Runs on a CPU (the laptop's 4 GB graphics card is optional). No real patient data anywhere. Internet only for the one-time model download.

## Left to the builder
Page layout details, note templates, internal helper names.
