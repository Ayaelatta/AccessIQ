# AccessIQ — HTA intelligence

An independent, AI-assisted software research prototype by Aya Elatta, designed to organize and review health technology assessment evidence. This is a local Python workbench. It is not clinical or reimbursement decision software.

**[Explore the interactive AccessIQ portfolio](https://accessiq-hta-aya.glitteringtruffle3.chatgpt.site)** · [Technical performance report](docs/performance-report-v06.pdf)

## What it does

- Import registered NICE final-guidance PDFs and fingerprint exact source bytes with SHA-256.
- Extract page text and rank relevant pages using BM25-style lexical retrieval.
- Run structured LLM extraction on retrieved pages or the complete document.
- Compare evidence, review source citations and persist analyst review scores.
- Flag potential source/format/coverage problems without changing AI values or declaring them verified.

## Local setup

Python 3.10+ recommended. From this project's root:

```bash
python -m pip install -r requirements.txt
python -m dashboard.server
```

Open http://127.0.0.1:8501. Upload your own final guidance PDFs via Evidence explorer. The library starts without PDFs; the registered official links are in `data/document_manifest/appraisals.csv`. The benchmark snapshot fingerprints are archived separately; current downloads may differ.

Optional Gemini setup (Bash, in the same terminal before starting the server):

```bash
read -rs -p "Gemini API key: " GEMINI_API_KEY; echo
export GEMINI_API_KEY
export ACCESSIQ_PROVIDER=gemini
read -r -p "Available Gemini model ID: " ACCESSIQ_MODEL
export ACCESSIQ_MODEL
python -m dashboard.server
```

Use a model actually available to your account which supports structured JSON responses. Quotas and charges may apply. For OpenAI use `ACCESSIQ_PROVIDER=openai`, `OPENAI_API_KEY` and a supported model ID. Search and field retrieval work without API credentials. Extraction requires explicit consent to send document text. Never commit keys or private PDFs. The benchmark used Gemini 3.5 Flash-Lite as recorded in the exported runs.

## Architecture

```text
PDF -> hash + page extraction -> search/ranked section coverage
                                   |
                       retrieved or full-document text
                                   |
                           structured LLM extraction
                                   |
                   citation checks + review workbench
                                   |
                        JSON runs / review export
```

The backend is bound to loopback. Do not expose the local server on the internet or place API credentials in browser code. The public-facing portfolio is a separate static, precomputed demonstration of archived results.

## Preliminary evaluation — v0.6, not v0.7

Three held-out NICE appraisal snapshots (TA664, TA1026, TA924), twelve fields each, two methods; six first successful matching runs, 72 field outputs. TA875 was used for development and excluded. The reference and scoring were AI-assisted and source-grounded, not independent human validation.

| Measure | Retrieval-assisted | Full-document |
| --- | ---: | ---: |
| Strict field correctness | 22/36 (61.1%) | 20/36 (55.6%) |
| Citation support (reported fields only) | 31/33 (93.9%) | 28/35 (80.0%) |
| Pages supplied | 60 | 88 |
| Prompt tokens | 36,815 | 47,617 |
| Machine seconds (aggregate) | 16.77 | 17.21 |

Second AI-model verification reviewed 13 selected fields: agreement on correctness 13/13 and citation support 12/13. This is not independent human review. The small paired pilot does not establish general superiority, time savings in the workflow, clinical safety or cost savings. A post-pilot v0.7 revision cannot be described as validated until evaluated on new unseen appraisals. See `docs/evaluation.md` and `docs/performance-report-v06.pdf`.

## v0.7 changes

- Section-aware retrieval for recommendation, implementation and product information; extra ICER context queries.
- Explicit scenario/comparator/population tuples, reporting-status checks and clinically relevant caveats in the prompt.
- Additional review flags for broad scenario statements, absent numeric estimates and funding conditions.
- Prior results remain immutable. Quality flags are heuristic and may miss errors or over-flag; do not treat them as correctness scores.

## Test locally

```bash
python -m unittest discover -s tests -v
```

Mock transport and deterministic regression tests check engineering behavior, not model quality. Optional development-source integration test requires the exact TA875 source.

## Data, reuse and attribution

Original guidance documents belong to their respective rights holders; they are intentionally not included in this repository. Refer to the registered official links and respect their reuse terms. Never commit provider credentials, local run exports or raw evidence without reviewing permissions. No affiliation or endorsement is implied. Source release licensing remains for the project lead to decide.

## Portfolio demo

`portfolio/index.html` is a static replay of real v0.6 outputs and review labels and does not call an API. Open it locally or serve that directory on a static hosting service after reviewing public sharing and licensing. It contains no original source PDFs, keys or private runtime records; it links to official guidance and discloses archived snapshots.
