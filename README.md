**Measured on 200 made-up notes in held-back layouts (AMD Ryzen 5 5600H laptop, CPU only): 90.1% of planted identifiers caught, but 79.0% of notes still leaked at least one (US identifier kinds: 91.3% and 69.5%). Real notes will likely do worse.**

# Veil: clinical note de-identification

Removes patient identifiers from English clinical notes on your own machine, and sends doubtful items to a person before anything is exported.

This tool supports de-identification. Using it does not make an organisation compliant with HIPAA or GDPR, and its output must not be treated as safe to share without reading it.

## What it does

1. Paste a note and pick a rule set: **US (HIPAA Safe Harbor)** or **EU (GDPR)**.
2. See the original beside the safe copy, with doubtful items listed.
3. Remove or keep each doubtful item, and mark anything that was missed. With the keyboard: J and K move, R removes, I keeps, N jumps to the next open item, M marks the selected text.
4. Copy or download the output, plus an audit file with hashes, positions and decisions but no note text. All of these are blocked while any doubtful item is undecided.

![Annotated note and review gate in US Safe Harbor mode](docs/screenshots/review-us.png)

![Unlocked de-identified output in EU GDPR mode](docs/screenshots/output-eu.png)

Two detectors, "rules" and "model", look at the note. Anything either one finds is covered. An item goes to review when only the model found it with a score under 0.80, when the two disagree on its kind, or when a number of 5 or more digits matched nothing.

| Rule set | What changes | Label on the output |
|---|---|---|
| US | Names, organisations, places smaller than a state, all ZIP codes, contact details and ID numbers are replaced. Dates keep only the year. Ages over 89 become "90+". | "Safe Harbor identifiers removed where detected" |
| EU | All of the above, plus occupation and race, religion, sexuality and political views. Ages become 10-year bands. Repeated people get numbered tags within one note. No key is saved. | "De-identified, still treat as personal data" |

The server listens on 127.0.0.1 only, stores nothing, and does not log note text. After the one-time model download it works without a network.

## Results

Made-up notes with identifiers planted at known positions, from a fixed seed. The held-back layouts were used only for this score.

| Held-back layouts (200 notes, 3,100 identifiers) | Simple patterns | Rules | Model | Combined |
|---|---|---|---|---|
| Notes with a leak, all kinds | 100.0% | 100.0% | 100.0% | **79.0%** |
| Notes with a leak, US kinds | 100.0% | 100.0% | 100.0% | **69.5%** |
| Recall, all identifiers | 38.6% | 72.5% | 75.0% | **90.1%** |
| Recall, US kinds | 41.3% | 75.2% | 76.2% | **91.3%** |
| Precision | 100.0% | 90.6% | 99.2% | 90.8% |
| "Parkinson's disease" left alone | 100.0% | 100.0% | 100.0% | 100.0% |
| "Dr. Parkinson" covered | 0.0% | 0.0% | 0.0% | 0.0% |

On the development layouts (200 notes, the ones seen while building) the combined system caught 97.1%, leaked in 22.0% of notes, and covered "Dr. Parkinson" every time. The gap between the two is the more useful number: a note written in an unfamiliar style fares much worse.

How to read it:

- "Caught" means every letter and digit of the identifier was covered. Items waiting for review count as covered, because export is blocked until a person decides. A person who chooses "keep" on a real identifier lets it through. The combined system raised 3.21 review items per held-back note.
- `make eval` prints every category. It replays model outputs recorded once from the pinned model, so it needs no model download. After changing the model or its settings, run `python -m evals.run --record`.

## Known limitations

- **Weak categories on the held-back layouts:** device serial numbers (6% caught), vehicle plates (13%), race, religion, sexuality and politics (65%, EU only), occupation (80%, EU only), names (88.3%).
- **Bare surnames are missed.** "dr Parkinson to review" and "Attending: Parkinson." were caught by neither detector. Read every safe copy for names.
- **Made-up data only.** The notes are short, tidy templates, and the same author wrote the templates and the fixed rules. No real patient data was used, so there is no evidence about real notes.
- **English only.** No scans, images, PDFs or audio. No German or other languages.
- **The 0.80 review threshold is a starting choice,** not a calibrated probability.
- **Dates** without a four-digit year become "[DATE]". Numbers under 5 digits that match no pattern are not flagged.
- **US rule set:** occupation and sensitive traits are highlighted as found but left in the text, because Safe Harbor does not list them. Safe Harbor also requires that the organisation has no actual knowledge that what remains could identify the person; software cannot check that.
- **EU rule set:** removing identifiers from free text does not show that a person cannot be identified. Treat the output as personal data.
- **Marking by hand** covers only the range you select. Repeats of the same word must be marked separately.
- The model is slow to load (up to about 40 seconds on first use on the test laptop).
- The legal summaries in `docs/` have not been checked by a lawyer.

## Run it

Needs Python 3.13 and [uv](https://docs.astral.sh/uv/). Installing and downloading the model are the only steps that use the network.

```sh
uv venv --python 3.13
uv pip install -e ".[dev]"
python -m veil.model download   # once, about 130 MB
python -m veil.app              # http://127.0.0.1:8000
```

The built interface is in `veil/web/`, so running Veil needs no Node. After changing `frontend/`, run `make ui` (Node 22.18 or newer).

Activate the environment first (`.venv\Scripts\activate` on Windows, `source .venv/bin/activate` on Linux), or pass its interpreter to make: `make test PYTHON=path/to/python`.

```sh
make test         # fast tests, no model needed
make test-model   # tests that load the real model
make eval         # the comparison table, no model needed
```

With Docker on Linux (host networking, because the server only listens on 127.0.0.1):

```sh
docker build -t veil .
docker run --rm --network host veil
```

## Built on

Third-party plumbing and detectors. Licence notices are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

| Dependency | Role | Licence |
|---|---|---|
| Presidio Analyzer, spaCy, en_core_web_sm | pattern matching and general name finding behind "rules" | MIT |
| OpenMed, OpenMed-PII-ClinicalE5-Small-33M-v1 | the "model" detector | Apache-2.0 |
| intfloat/e5-small-v2 | base of that model | MIT |
| Transformers, huggingface_hub | model loading | Apache-2.0 |
| PyTorch | model runtime | BSD-3-Clause and others |
| FastAPI, Pydantic | server and input checks | MIT |
| Uvicorn, tldextract | server, offline domain check | BSD-3-Clause |
| React, Vite | the interface and its build | MIT |

Veil's own work:

- **Combiner** (`veil/combine.py`): merging the two detectors and deciding what is doubtful.
- **Policies** (`veil/policy.py`): the US and EU rewrite rules.
- **Review gate** (`veil/service.py`, `frontend/`): no export until every doubtful item is decided.
- **Evaluation** (`evals/`): the made-up note generator, held-back layouts and leak scoring.
- Plus the keyword patterns and clean-up filters in `veil/rules.py`, and the chunking in `veil/model.py`.

The model and the detectors were not trained or built by this project.

## Licence

MIT for Veil's own code. See [LICENSE](LICENSE).

[Design](docs/superpowers/specs/2026-12-19-veil-design.md) · [Implementation plan](docs/superpowers/plans/2026-12-19-veil.md)
