# Veil — Local-First Clinical Note De-identification Workbench

**Clinical NLP · PHI/PII De-identification · Hybrid Rule + Local NER Ensemble · Human-in-the-Loop Review Gate · FastAPI · React + TypeScript**

**[Live Browser Demo](https://manojdevarajulu.github.io/Veil/)** *(rules-only preview in your browser with synthetic data; run locally below for the full Presidio + spaCy + clinical NER ensemble)*

Veil removes direct and contextual patient identifiers from English clinical notes **100% locally on your machine**. It pairs deterministic pattern rules (Presidio + spaCy) with a local clinical transformer NER model (`OpenMed-PII-ClinicalE5-Small-33M-v1`), merges overlapping spans through an uncertainty combiner, applies **US (HIPAA Safe Harbor)** or **EU (GDPR)** rewrite rules, and blocks export until a human reviewer resolves every doubtful finding.

> [!NOTE]
> Veil assists clinical de-identification workflows on English free text. Using it does not confer HIPAA or GDPR compliance, and exported text should be reviewed before sharing.

## Screenshots

![Annotated note and review gate in US Safe Harbor mode](docs/screenshots/review-us.png)

![Unlocked de-identified output in EU GDPR mode](docs/screenshots/output-eu.png)

## Key Capabilities

- **Zero-egress local inference:** After a one-time model download, Veil runs offline (`OPENMED_OFFLINE=1`, `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`) bound strictly to `127.0.0.1:8000` with zero telemetry, zero persistence, and disabled access logs (`access_log=False`).
- **Dual-detector ensemble (`veil/rules.py`, `veil/model.py`, `veil/combine.py`):** Unions pattern rules and clinical NER spans so either detector can catch missed identifiers, preserving clinical disease eponyms (e.g., `"Parkinson's disease"`) while flagging ambiguous items for review:
  - Model-only spans below the `0.80` score threshold
  - Category disagreements between rules and NER
  - Unmatched numeric sequences of `5` or more digits
- **Server-enforced human review gate (`veil/service.py`):** `POST /api/export` recomputes findings and rejects export (`409 Conflict`) if any doubtful finding remains undecided, guaranteeing UI tampering cannot bypass review.
- **US & EU rewrite policies (`veil/policy.py`):**

| Rule set | Rewrite behavior | Export label |
|---|---|---|
| **US (Safe Harbor)** | Replaces names, organisations, locations smaller than a state, all ZIP codes, contact info, and IDs; reduces dates to year; caps ages > 89 as `90+`. | `"Safe Harbor identifiers removed where detected"` |
| **EU (GDPR)** | Also removes occupations and sensitive traits, bands ages into 10-year ranges, and assigns consistent per-note tags (`[NAME_1]`, `[NAME_2]`) without storing keys. | `"De-identified, still treat as personal data"` |

- **Keyboard-driven React workbench (`frontend/`):** Inline highlight inspection, `J`/`K` navigation, `R` (remove) / `I` (keep) / `N` (next open), manual text-selection marking (`M`), safe `.txt` download, and metadata-only `veil-audit.json` (hashes, offsets, and decisions — no clinical text).
- **Build-time XSS & bundle hardening (`frontend/plugins/hardenBundle.ts`, `veil/app.py`):** Enforces `Content-Security-Policy: default-src 'self'; script-src 'self'; frame-ancestors 'none'`, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, strips raw-HTML sinks and literal external URLs from the compiled React bundle, and aligns Python Unicode code-point indices with browser UTF-16 selections (`frontend/src/lib/offsets.ts`).

## API Endpoints

- `GET /api/health` — returns detector readiness (`rules` and cached `model` status).
- `POST /api/redact` — detects identifiers and builds an initial redacted preview for `profile` (`"us"` or `"eu"`).
- `POST /api/export` — validates reviewer `decisions` and manual `added` spans, then returns the final redacted output.

## Evaluation & Benchmarks

Evaluated on a synthetic clinical note benchmark (`evals/`) comparing regex baselines, rules alone, NER model alone, and Veil's combined ensemble across **200 held-back layout notes (3,100 planted identifiers, CPU-only)** and **200 development layout notes**:

| Held-back layouts (200 notes, 3,100 identifiers) | Simple patterns | Rules | Model | Combined |
|---|---:|---:|---:|---:|
| Recall, US identifier kinds | 41.3% | 75.2% | 76.2% | **91.3%** |
| Recall, all identifiers | 38.6% | 72.5% | 75.0% | **90.1%** |
| Precision | 100.0% | 90.6% | 99.2% | **90.8%** |
| `"Parkinson's disease"` preserved | 100.0% | 100.0% | 100.0% | **100.0%** |

- On development layouts (`200` notes), the combined pipeline achieved **97.1% overall recall** (`97.7%` US kinds) and **96.7% precision**.
- Across held-back layouts, the combiner escalated **3.21 review items per note** to the human gate (`make eval` replays recorded predictions deterministically without downloading the model; run `python -m evals.run --record` after model updates). Synthetic templates are cleaner than real clinical free text, so sparse formats (such as device serials, vehicle plates, and bare surnames without titles) still rely on the reviewer gate.

## MCP Server & Reply Restoration

Veil ships a zero-dependency `stdio` MCP server (`veil/mcp_server.py`, JSON-RPC 2.0) and an in-browser **Restore AI reply** panel in the Output tab so teams can redact before sending to an LLM and restore tokens locally without leaving the machine:

- **`veil_detect`** — detect PHI/PII spans with offsets, categories, sources, and `needs_review` flags.
- **`veil_redact`** — fail-closed reversible redaction returning `redacted_text`, local `token_map` (`[NAME_1]`, `[MRN_1]`, ...), `sha256`, and `counts_by_category`. Set `strict_review: true` to block output whenever ambiguous spans require human review; any detector exception fails closed without leaking raw text.
- **`veil_restore`** — single-pass, byte-exact restoration of placeholders from `token_map` (longest-token-first, so `[NAME_10]` never collides with `[NAME_1]`).
- **`veil_audit`** — PHI-free audit summary (SHA-256 digest, character count, and counts by category only).

```json
{
  "mcpServers": {
    "veil": {
      "command": "python",
      "args": ["-m", "veil.mcp_server"]
    }
  }
}
```

See [SECURITY.md](SECURITY.md) for the data-handling boundary and limitations.

## Run Locally

Needs Python 3.13 and [uv](https://docs.astral.sh/uv/). Installing dependencies and caching the ~130 MB model are the only steps that use the network:

```sh
uv venv --python 3.13
uv pip install -e ".[dev]"
python -m veil.model download   # one-time ~130 MB model download
python -m veil.app              # serves UI + API on http://127.0.0.1:8000
```

Pre-built static frontend assets are checked into `veil/web/`, so Node is only needed if editing `frontend/` (`make ui` requires Node 22.18+).

```sh
make test         # unit & security tests (no model download required)
make test-model   # integration tests against the local NER model
make eval         # synthetic benchmark table (offline replay)
```

With Docker (Linux host networking for `127.0.0.1` binding):

```sh
docker build -t veil .
docker run --rm --network host veil
```

## Tech Stack & Notices

| Layer | Technologies | Licence |
|---|---|---|
| Backend & API | Python 3.13, FastAPI, Pydantic, Uvicorn | MIT / BSD-3-Clause |
| Rule & Pattern Detection | Microsoft Presidio Analyzer, spaCy (`en_core_web_sm`), `tldextract` | MIT / BSD-3-Clause |
| Local Clinical NER | OpenMed (`OpenMed-PII-ClinicalE5-Small-33M-v1`), `e5-small-v2`, Transformers, PyTorch (CPU) | Apache-2.0 / MIT / BSD-3-Clause |
| Frontend Workbench | React 19, TypeScript, Vite (with custom bundle hardening plugin) | MIT |

Licence notices for all direct dependencies travel in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Veil's original code (`veil/`, `frontend/`, `evals/`, `tests/`) is licensed under MIT — see [LICENSE](LICENSE).

[Design Spec](docs/superpowers/specs/2026-12-19-veil-design.md) · [Implementation Plan](docs/superpowers/plans/2026-12-19-veil.md)
