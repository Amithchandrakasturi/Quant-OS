# Final Implementation Plan

This is the consolidated implementation plan from the ChatGPT/Gemini discussion in
`C:\Users\amith\Downloads\Untitled 7 (1).md`.

## Final Decision

Quant OS is not a mega-prompt and not a collection of markdown prompt agents.

It is a **Curriculum Compiler + Verification Engine**:

```text
Ontology -> Retrieval -> Compilation -> Verification -> Human Approval -> Export
```

LLMs are used only where deterministic code is weak: synthesis, ranking, rubric
judgment, and explanation. Deterministic code owns schemas, graph validation,
dependency resolution, workload counting, URL checks, duplicate checks, and test
execution.

## Core Principles

1. No hallucinated resources.
2. No raw text as inter-agent state; use typed models.
3. Concepts come before resources. Resources justify concepts; they do not define them.
4. Ontology quality is the bottleneck.
5. Build the smallest pipeline that proves the idea before scaling.
6. Validate first with Linear Algebra, Probability, and Python.
7. Human approval is required before accepting generated curriculum output.
8. Quant OS compiles verified curricula; it does not become an LMS, Anki clone, trading bot, or interview simulator.

## Agreed V1 Scope

V1 proves one thing:

> Can a typed, tool-backed curriculum compiler produce one verified module better than careful manual curation?

V1 does not attempt the full 3-year curriculum. It compiles one small topic first.

## Phase 0: Ontology And Schemas

Goal: make the knowledge graph testable software.

Deliverables:

- Pydantic schemas for concepts, edges, sources, resources, modules, and evaluation scores.
- Versioned ontology folder, starting with `ontology/v0.1`.
- Stable opaque IDs plus human slugs and display names.
- Typed dependency edges: `hard_prereq`, `soft_prereq`, `contextual`, `reference`.
- Aliases for retrieval and matching.
- Competencies embedded directly inside `ConceptNode` for V1.
- Evidence source references for every concept.
- Deterministic ontology tests: duplicate IDs, duplicate slugs, missing sources, missing dependencies, cycles, and disconnected components.

Granularity rule:

- One concept node means one independently assessable concept.
- It must have one dominant learning objective.
- It must be independently verifiable.
- It must be schedulable without subdivision.
- It should take roughly 2-5 focused hours for an average motivated learner.

## Phase 1: One Micro-Pipeline

Build only this pipeline:

```text
ConceptNode
  -> Retriever
  -> Resource candidates
  -> LLM ranker/compiler
  -> CurriculumModule JSON
  -> Deterministic validator
  -> Human approval
```

The first target should be one topic, such as:

- Linear Algebra: vector spaces and linear transformations
- Probability: random variables and expectation
- Python: scientific Python foundations

Do not build multi-agent bloat yet. One sequential pipeline is enough.

## Phase 2: Three-Topic Trial

Run the pipeline on:

1. Linear Algebra
2. Probability
3. Python

Evaluate each output using property-based checks:

- prerequisites satisfied
- all referenced concepts exist
- all URLs verify
- estimated workload stays within budget
- no obvious duplicate resources
- difficulty progression is reasonable
- deliverables are concrete and testable
- human reviewer can explain why each resource was selected

## Phase 3: Scale Only After Proof

Only after the three-topic trial consistently beats manual curation:

- add more domains,
- add richer retrieval tools,
- add embedding-based overlap detection,
- add prompt/model versioning,
- add cached runs,
- add stronger benchmark suites.

## Explicit Non-Goals

Quant OS will not initially:

- teach lessons interactively,
- quiz the learner,
- track retention,
- schedule spaced repetition,
- run trades,
- become a portfolio tracker,
- guarantee jobs or investment performance,
- simulate thousands of learner personas,
- build a custom governance platform,
- build Neo4j/Postgres infrastructure before local files stop working.

## Current Repository Direction

The repository starts with a minimal but real Phase 0:

```text
docs/
ontology/
quant_os/
scripts/
tests/
```

The next implementation step after Phase 0 validation is `retriever.py`, but it
should not be written until the ontology validator is passing.
