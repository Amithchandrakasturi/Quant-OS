# Quant OS

Open-source curriculum compiler and knowledge infrastructure for quantitative finance.

This repository is a **Curriculum Compiler + Verification Engine**, not a
chatbot, LMS, trading platform, or prompt collection. The eventual target is an
"OSSU for Quant Finance" — a typed, verifiable, dependency-aware degree-scale
curriculum that compiles one topic at a time and rejects hallucination at the
gate. See `docs/final-implementation-plan.md` for the design discussion and
`docs/CHANGELOG.md` for every deviation from that design (with reasons).

## Current phase

Phase 0 (ontology + schemas) is complete and committed. Phase A
(stabilize + commit) is the next milestone. The first Linear Algebra
micro-ontology is seeded and validated.

Implemented now:

- `quant_os/schema.py` — Pydantic source-of-truth models. `Resource.why_not_alternatives` is REQUIRED at >=20 chars, enforcing Constitution P4 at parse time.
- `quant_os/ontology.py` — `networkx` DAG loader + cycle/reachability/duplicate/alias/evidence-source validators.
- `quant_os/retriever.py` — Google CSE + seeds.yaml fallback, real HTTP HEAD/GET liveness probing.
- `quant_os/compiler.py` — single-stage LLM compile, strict coercion, offline ghost module for API-free dry runs.
- `quant_os/llm.py` — model-agnostic client (Ollama / OpenAI / Anthropic).
- `quant_os/eval.py` — deterministic property-based gate (no LLM judge in Phase 1).
- `ontology/v0.1/concepts.yaml` — first 12 Linear Algebra micro-nodes.
- `ontology/v0.1/sources.yaml` — evidence-source provenance (MIT OCW, Strang, Axler, Trefethen & Bau).
- `ontology/v0.1/seeds.yaml` — hand-verified seed URLs with `verified_by` + `http_status` + `last_verified` provenance fields.
- `scripts/validate_ontology.py` — concept-graph integrity gate.
- `scripts/validate_seeds.py` — seeds provenance gate (Phase A2).
- `docs/constitution.md` — the ten immutable rules every compile run obeys.
- `docs/CHANGELOG.md` — records every schema deviation with Revision / Claim / Reason.
- `docs/final-implementation-plan.md` — phased execution plan from the design discussion.

## Setup

Open PowerShell in this repository folder:

```powershell
cd C:\Users\amith\Quant-OS
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Run the ontology validator:

```powershell
.\.venv\Scripts\python.exe scripts\validate_ontology.py
```

Run the seeds provenance validator:

```powershell
.\.venv\Scripts\python.exe scripts\validate_seeds.py
```

Run tests:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

## Phase 1: Compile One Module

The Phase 1 pipeline is:

```text
ConceptNode -> Retriever -> Compiler -> Validator -> Human Approval -> Export
```

It compiles ONE curriculum module for ONE concept and pauses for your `y/n`
approval. It does not build the full degree.

### Quick start (offline, no API keys)

Uses the hand-verified `ontology/v0.1/seeds.yaml` and skips the LLM call:

```powershell
.\.venv\Scripts\python.exe scripts\compile_module.py eigenvalues-and-eigenvectors --no-llm
```

Type `y` at the prompt to approve and write `out/module.json`.

### Real run with an LLM

To actually exercise the compiler (LLM ranks resources against the
Constitution), pick one provider:

**Option A: Local model via Ollama (free)**

1. Install Ollama from <https://ollama.com/download/windows>
2. Pull a model good at JSON:
   ```powershell
   ollama pull qwen2.5:7b-instruct
   ```
3. Run the compiler:
   ```powershell
   $env:QUANTOS_LLM_PROVIDER = "ollama"
   .\.venv\Scripts\python.exe scripts\compile_module.py eigenvalues-and-eigenvectors
   ```

**Option B: OpenAI (cheap, reliable, ~$0.01 per run)**

```powershell
$env:QUANTOS_LLM_PROVIDER = "openai"
$env:OPENAI_API_KEY = "sk-..."
.\.venv\Scripts\python.exe scripts\compile_module.py eigenvalues-and-eigenvectors
```

**Option C: Anthropic Claude**

```powershell
$env:QUANTOS_LLM_PROVIDER = "anthropic"
$env:ANTHROPIC_API_KEY = "sk-ant-..."
.\.venv\Scripts\python.exe scripts\compile_module.py eigenvalues-and-eigenvectors
```

### Real retrieval via Google Custom Search

Without Google keys the retriever falls back to `seeds.yaml`. To use live web
search (better coverage, finds new resources):

1. Go to <https://console.cloud.google.com/> and sign in.
2. Click the project dropdown at the top -> **New Project** -> name it
   `quant-os` -> **Create**.
3. In the left menu: **APIs & Services -> Library** -> search
   `Custom Search API` -> click it -> **Enable**.
4. In the left menu: **APIs & Services -> Credentials** -> at the top click
   **+ CREATE CREDENTIALS -> API key**. Copy the key string. This is your
   `GOOGLE_API_KEY`.
5. Go to <https://programmablesearchengine.google.com/> (note: this is a
   separate Google property from Cloud Console).
6. Click **Add** to create a new search engine.
7. In **Sites to search**, select **Search the entire web** (Important: any
   other option restricts results to your listed sites).
8. Click **Create**. On the next page click **Customize**. Copy the
   `cx=...` value from the search engine details. This is your
   `GOOGLE_CSE_ID`.
9. Put both values into your `.env` file (copy `.env.example` first):
   ```powershell
   Copy-Item .env.example .env
   ```
   Edit `.env` in VS Code:
   ```env
   GOOGLE_API_KEY=AIza...
   GOOGLE_CSE_ID=a1b2c3d4e5f6g
   ```
10. Run with live retrieval:
    ```powershell
    .\.venv\Scripts\python.exe scripts\compile_module.py eigenvalues-and-eigenvectors --google
    ```

### Flags

- `--no-llm`       Offline dry run using `seeds.yaml`. No LLM call.
- `--google`       Use Google Custom Search instead of seeds.
- `--no-verify`    Skip HTTP HEAD URL verification (faster, less strict).
- `--json-out P`   Write the approved module to path `P` as JSON.
- `--yes`          Auto-approve at the human gate (CI use).
- `--ontology-dir D`  Use a different ontology version directory.

### Evaluation gate

A module is accepted only when ALL of these hold:

- All deterministic checks in `quant_os/eval.py` pass (static_checks_passed).
- Total property score >= 85/100.
- You type `y` at the human approval prompt.

If any check fails the CLI prints the failure list and exits non-zero.
