# Quant OS CHANGELOG

Schema and design decisions that deviate from the "final schema" proposed in
the design discussion preserved at `docs/final-implementation-plan.md`. Per
the Phase A3 mandate: keep our stricter on-disk schema, document deviation.

Conventions:

- **Revision** is the on-disk shape.
- **Claim** cites the `.md` claim it overrides.
- **Reason** records why it won.

---

## 2026-07-09 — Phase A foundation

### A1. P4 enforced as a failure, not a warning

- **Claim** (`.md` round 5, P4): every recommendation must answer "why not
  another".
- **Revision**: `Resource.why_not_alternatives: str = Field(..., min_length=20)`
  in `quant_os/schema.py`. `eval._check_resource_url_liveness` returns a
  failure (not a warning) when this field is absent or shorter than 20 chars.
  `compiler._coerce_module` no longer substitutes `"NOT PROVIDED"` filler
  text when the LLM omits the field.
- **Reason**: the Constitution is the immutable contract. A warning
  rubber-stamps P4 violations through the gate; a failure forces the LLM
  (or a human seed-edit) to actually answer the question. Aligns the eval
  gate with P4 verbatim.

### A2. seeds.yaml provenance hardened with `verified_by` and `http_status`

- **Claim** (`.md` round 4, anti-hallucination): "No hallucinated resources.
  The retriever must return a URL that responds with HTTP 200." Notes added
  in round 6 (final schema) did not require provenance audit fields.
- **Revision**: every entry in `ontology/v0.1/seeds.yaml` now has three
  auditability fields:
  - `verified_by`       persona who performed the verification
  - `http_status`       real result of the last HEAD/GET probe (200-599)
  - `last_verified`     ISO date stamped together with `http_status`
- The new `scripts/validate_seeds.py` fails the build if any entry is
  missing the three fields or if `last_verified` is older than 365 days.
  `tests/test_seeds.py` covers the happy path and three failure paths
  (missing `verified_by`, stale `last_verified`, duplicate URLs).
- A non-200 `http_status` is permitted when documented. SIAM's book page
  returns 403 to bot UAs but is human-accessible — recorded honestly
  rather than massaged to 200.

### A3. Schema deviations vs the `.md`'s "final schema" (round 7)

The `.md` lists a "final schema" in the closing message. We kept ours.
Each deviation below records what we kept, what the `.md` proposed, and
why ours won.

#### A3.1 `Candidate` kept with `http_status`, `dead`, `final_url`

- **`.md` claim**: "Resource.image of overlap_hash" — the retriever
  candidate model was not specified in the `.md`'s final schema.
- **Kept**: `quant_os/retriever.Candidate` with `http_status: int | None`,
  `dead: bool`, and `final_url: str | None`. These exist because the
  retriever performs real HTTP HEAD/GET to confirm URLs are alive.
- **Reason**: a compiler that does not record the actual probe result
  cannot replay a failed compile run; "the URL was alive in 2026-07-09"
  is a real claim, not a configuration setting. Removing these would
  regress Deterministic Verifier (`.md` round 2: "the LLM never invents
  URLs").

#### A3.2 `Resource.overlap_hash` slot kept (unpopulated for now)

- **`.md` claim** (round 3, Gemini): embeddings detect overlap before
  LLM judge.
- **Kept**: `Resource.overlap_hash: str | None`. Unpopulated in Phase 1
  because we have no embedding pipeline.
- **Reason**: keeping the slot preserves the desired end-state schema
  without committing to an embedding implementer today. Avoids the churn
  of touching every conceptual `Resource` later.

#### A3.3 Merged Concept + Competency layers (collapsed 4 → 1)

- **`.md` claim** (round 6): four distinct layers — Concept Ontology,
  Competency Graph, Resource Graph, Curriculum Graph.
- **Kept**: `ConceptNode` carries `competencies: list[str]` as a merged
  competency array. Per Phase A4 decision on the })).md thread.
- **Reason** (from the user's own decision on the thread): four synced
  graphs are infrastructure bloat for v1; a competency array inside a
  `ConceptNode` keeps competency testability (`mastery_checks` are
  independently gradable) without four graph layers to reconcile.
  Migrating to a separate Competency Graph is structurally possible
  later if the array proves too lossy.

#### A3.4 Binary `is_core` / `is_emerging` instead of confidence floats

- **`.md` claim** (round 6): "every edge and every concept should carry
  confidence. 0.99 for Hull/Shreve/MIT/Princeton/CQF vs 0.61 for industry
  reports."
- **Kept**: `ConceptNode.is_core: bool` (found in 3+ canonical sources)
  and `ConceptNode.is_emerging: bool`. No floats.
- **Reason**: 0.99 vs 0.61 is false precision. Neither an LLM nor a human
  can objectively defend a 0.04 delta between two evidence sources.
  Binary projection records the ground truth (is this on a known core
  track or emerging practice?) and keeps eval stable. Cited friction
  in `.md` round 5 ("confidence calibration without empirical data is
  theater").

#### A3.5 `Resource.url` is `HttpUrl | None`, not bare `str`

- **`.md` claim**: the round-7 final schema wrote `url: str`.
- **Kept**: Pydantic `HttpUrl | None` so malformed URLs fail at parse
  time, not at retriever HEAD time.
- **Reason**: stricter parse = cheaper parser error = earlier feedback.
  Multiple `.md` rounds explicitly demanded "JSON validation 100%". This
  is the strictest available.

#### A3.6 `EdgeType` enum names are lower-snake, not SCREAMING_SNAKE

- **`.md` claim**: `HARD_PREREQ` etc. (Gemini's final schema block).
- **Kept**: `EdgeType.HARD_PREREQ = "hard_prereq"`. The enum names match
  Gemini's request; the pythonic value strings are kebab-case-ish.
- **Reason**: round-7 final schema used the same `"hard_prereq"` value
  strings. No deviation actually — listed here only to confirm.

### A4. Authoring front-end decision deferred to Phase C scale

- The `.md`'s later rounds argued for Obsidian + frontmatter exporter
  when the ontology crosses ~200 nodes.
- **Current**: hand-authored YAML plus `pydantic` runtime validation.
- **Decision**: stay hand-authored until ~200 nodes, then build the
  exporter. Captured in this CHANGELOG so the future migration is not
  a surprise.

---

## Upcoming entries

Phase B (engine hardening), Phase C (ontology expansion), Phase D
(scheduler), Phase E (degree verification) will append their own
CHANGELOG entries with the same Revision / Claim / Reason format.
