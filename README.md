# Quant OS

Open-source curriculum compiler and knowledge infrastructure for quantitative finance.

This repository is starting as a **Curriculum Compiler + Verification Engine**, not a
chatbot, LMS, trading platform, or prompt collection.

The first objective is deliberately small:

1. Define strict schemas.
2. Seed a tiny, testable ontology.
3. Validate the ontology deterministically.
4. Compile one topic only after the data model is stable.

## Current Phase

Phase 0: ontology and schemas.

Implemented now:

- `quant_os/schema.py` defines the Pydantic source-of-truth models.
- `ontology/v0.1/concepts.yaml` contains the first Linear Algebra micro-ontology.
- `ontology/v0.1/sources.yaml` records source provenance.
- `scripts/validate_ontology.py` validates IDs, slugs, dependencies, evidence, and graph cycles.
- `docs/final-implementation-plan.md` records the final architecture agreed from the design discussion.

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

Run tests:

```powershell
.\.venv\Scripts\python.exe -m pytest
```
