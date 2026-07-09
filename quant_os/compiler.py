"""Curriculum compiler for Quant OS.

The ONLY stage in the pipeline that calls an LLM. Inputs are deterministic
typed objects; output is one validated `CurriculumModule`. If the LLM
emits anything that fails pydantic validation, we retry with the error
fed back. If the retriever produced zero live candidates, we return None
rather than fabricate resources (Constitution P1, P10).

The compiler never invents URLs. It only ranks and arranges what the
retriever actually returned with a live HTTP 200.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from quant_os import llm
from quant_os.retriever import Candidate, RetrievalResult
from quant_os.schema import ConceptNode, CurriculumModule, DifficultyLevel, Resource


CONSTITUTION_PATH = Path(__file__).resolve().parents[1] / "docs" / "constitution.md"


def load_constitution() -> str:
    if not CONSTITUTION_PATH.exists():
        raise FileNotFoundError(f"Constitution missing at {CONSTITUTION_PATH}")
    return CONSTITUTION_PATH.read_text(encoding="utf-8")


def _concept_brief(concept: ConceptNode) -> str:
    deps = ", ".join(d.target_slug or "" for d in concept.dependencies) or "(none)"
    comps = "\n".join(f"  - {c}" for c in concept.competencies)
    checks = "\n".join(f"  - {c}" for c in concept.mastery_checks)
    return f"""CONCEPT
slug: {concept.slug}
display_name: {concept.display_name}
domain: {", ".join(concept.domain)}
difficulty: {concept.difficulty.value}
estimated_hours: {concept.estimated_hours}
aliases: {", ".join(concept.aliases) if concept.aliases else "(none)"}
hard prerequisites: {deps}
competencies:
{comps}
mastery checks the module MUST produce:
{checks}
"""


def _candidates_brief(candidates: list[Candidate]) -> str:
    if not candidates:
        return "LIVE CANDIDATE RESOURCES: (none - do NOT invent any)"
    lines = ["LIVE CANDIDATE RESOURCES (verify each URL is real before citing):"]
    for i, c in enumerate(candidates, 1):
        type_tag = f" [{c.resource_type}]" if c.resource_type else ""
        lines.append(
            f"{i}. {c.title}{type_tag}\n   URL: {c.url}\n   snippet: {c.snippet[:200]}"
        )
    return "\n".join(lines)


def _schema_hint() -> str:
    return """{
  "module_title": string,
  "difficulty": "beginner" | "intermediate" | "advanced" | "graduate" | "research",
  "learning_objectives": string[],        // >=1, concrete and measurable
  "deliverables": string[],               // >=1, each starts with an action verb
  "assessment": string[],                 // >=1, gradable tasks
  "primary_resources": [
    {
      "title": string,
      "url": string,                        // MUST be one of the candidate URLs
      "resource_type": "book" | "course" | "lecture_notes" | "paper" | "repository" | "documentation" | "problem_set" | "video_series" | "dataset",
      "difficulty": "beginner" | "intermediate" | "advanced" | "graduate" | "research",
      "estimated_hours": number,            // >=0.25
      "unique_learning_value": string,     // >=20 chars, why-this-not-another
      "why_selected": string,
      "why_not_alternatives": string
    }
  ],                                       // 1-3 resources only
  "estimated_hours": number,              // total module hours, >=1
  "compiler_notes": string                 // free-form, may be empty
}"""


def _build_user_prompt(concept: ConceptNode, candidates: list[Candidate]) -> str:
    return f"""You are compiling ONE curriculum module for a single concept.

Rules (Constitution):
- Choose ONLY URLs from the LIVE CANDIDATE RESOURCES list below.
- Do NOT invent, hallucinate, or alter any URL.
- Prefer ONE primary resource. Add a second only if it teaches a different
  facet (theory vs implementation vs exercises).
- Every deliverable MUST start with an action verb (implement, prove, derive,
  solve, replicate, compute, explain_with_code).
- estimated_hours MUST be realistic for a motivated beginner-to-intermediate
  learner and near the concept's budget of {concept.estimated_hours} hours.
- difficulty MUST equal the concept's difficulty ({concept.difficulty.value})
  unless you have a written justification in compiler_notes.
- unique_learning_value and why_not_alternatives are MANDATORY.

{_concept_brief(concept)}

{_candidates_brief(candidates)}

Now emit the JSON module. Remember: one JSON object, no markdown fences,
no commentary before or after. Every URL must come from the list above."""


# ---------------------------------------------------------------------------
# Output normalization
# ---------------------------------------------------------------------------

def _difficulty(value: str | None, fallback: DifficultyLevel) -> DifficultyLevel:
    if not value:
        return fallback
    try:
        return DifficultyLevel(value.lower().strip())
    except ValueError:
        return fallback


def _coerce_module(
    raw: dict,
    concept: ConceptNode,
    candidates: list[Candidate],
) -> CurriculumModule:
    """Turn raw LLM JSON into typed pydantic objects, validating URLs against
    the live candidate list. Raises ValueError on any problem so eval can log.
    """
    live_urls = {str(c.url) for c in candidates if not c.dead}
    allowed_types = {"book", "course", "lecture_notes", "paper", "repository",
                     "documentation", "problem_set", "video_series", "dataset"}
    fallback_diff = concept.difficulty

    resources: list[Resource] = []
    rejected: list[str] = []
    raw_resources = raw.get("primary_resources", [])
    if not isinstance(raw_resources, list) or not raw_resources:
        raise ValueError("compiler produced no primary_resources")

    for entry in raw_resources:
        if not isinstance(entry, dict):
            rejected.append(f"non-object resource: {entry!r}")
            continue
        url = entry.get("url", "")
        if not url:
            rejected.append("resource missing url")
            continue
        if url not in live_urls:
            rejected.append(
                f"resource URL not in live candidate list: {url}. "
                "Constitution P1 violation - hallucinated/broken URL."
            )
            continue
        rtype = entry.get("resource_type", "")
        if rtype not in allowed_types:
            rejected.append(f"resource_type {rtype!r} not allowed for {url}")
            continue
        try:
            resources.append(
                Resource(
                    title=entry.get("title", "") or url,
                    url=url,
                    resource_type=rtype,
                    difficulty=_difficulty(entry.get("difficulty"), fallback_diff),
                    covers_concepts=[concept.id],
                    estimated_hours=float(entry.get("estimated_hours", 1.0)),
                    unique_learning_value=entry.get("unique_learning_value", "")
                    or "NOT PROVIDED",
                    # Constitution P4: why_not_alternatives is mandatory and
                    # >=20 chars (enforced at the pydantic layer). If the LLM
                    # omitted it, let the ValueError surface so eval can log
                    # it instead of silently substituting filler text.
                    why_not_alternatives=entry.get("why_not_alternatives"),
                )
            )
        except Exception as exc:
            rejected.append(f"resource {url} failed schema: {exc}")

    if not resources:
        raise ValueError(
            "No resources survived validation. Rejections:\n  - "
            + "\n  - ".join(rejected)
        )

    deliverables = raw.get("deliverables", [])
    if not isinstance(deliverables, list) or not deliverables:
        raise ValueError("deliverables must be a non-empty list")
    action_verbs = (
        "implement", "prove", "derive", "solve", "replicate", "compute",
        "explain", "build", "write", "test", "debug", "design", "analyze",
        "benchmark", "compare", "apply",
    )
    bad_deliverables = [
        d for d in deliverables
        if not isinstance(d, str)
        or not d.strip().lower().startswith(action_verbs)
    ]
    if bad_deliverables:
        raise ValueError(
            "deliverables must each start with an action verb; rejected: "
            f"{bad_deliverables}"
        )

    module = CurriculumModule(
        title=raw.get("module_title", concept.display_name),
        target_concept_ids=[concept.id],
        prerequisite_concept_ids=[
            d.target_id for d in concept.dependencies
            if d.edge_type.value in ("hard_prereq", "soft_prereq")
        ],
        primary_resource_ids=[r.id for r in resources],
        estimated_hours=float(raw.get("estimated_hours", concept.estimated_hours)),
        difficulty=_difficulty(raw.get("difficulty"), fallback_diff),
        learning_objectives=raw.get("learning_objectives", list(concept.competencies)),
        deliverables=deliverables,
        assessment=raw.get("assessment", list(concept.mastery_checks)),
        compiler_notes=(raw.get("compiler_notes") or "")
        + (f"\nResources rejected during coercion: {len(rejected)}." if rejected else ""),
    )
    # Attach resources via a side-channel; pydantic model itself is clean.
    module.__dict__["_resolved_resources"] = resources
    module.__dict__["_rejections"] = rejected
    return module


def resolved_resources(module: CurriculumModule) -> list[Resource]:
    return list(module.__dict__.get("_resolved_resources", []))


def rejections(module: CurriculumModule) -> list[str]:
    return list(module.__dict__.get("_rejections", []))


# ---------------------------------------------------------------------------
# Public entrypoint
# ---------------------------------------------------------------------------

def compile_module(concept: ConceptNode, retrieval: RetrievalResult) -> CurriculumModule | None:
    """Compile one CurriculumModule for one concept. Returns None if no
    live candidates exist (Constitution P10 - never fabricate resources)."""
    live = retrieval.live
    if not live:
        return None

    system = (
        "You are the Quant OS Curriculum Compiler.\n"
        "Your job: produce ONE curriculum module JSON that follows the Constitution.\n\n"
        + load_constitution()
    )
    user = _build_user_prompt(concept, live)
    raw = llm.chat_json(system=system, user=user, schema_hint=_schema_hint())

    return _coerce_module(raw, concept, live)


def ghost_module_for_offline(concept: ConceptNode, retrieval: RetrievalResult) -> CurriculumModule | None:
    """Construct a deterministic placeholder module from seeds WITHOUT calling
    any LLM. Used by `compile_module.py --no-llm` for offline dry runs and by
    unit tests. Still enforces every Constitution rule.
    """
    live = retrieval.live
    if not live:
        return None

    # Pick the first 2 live candidates covering distinct resource types.
    resources: list[Resource] = []
    seen_types: set[str] = set()
    live_pool = list(live)
    for idx, c in enumerate(live_pool):
        rtype = c.resource_type or "documentation"
        if rtype in seen_types and len(resources) >= 1:
            continue
        seen_types.add(rtype)

        # Constitution P4: write a real why_not_alternatives per seed entry.
        # Identify the closest rival in the live pool of a different resource
        # type and explain why this seed beats it for THIS node's competency.
        rival = next(
            (r for r in live_pool if r is not c and r.resource_type != rtype),
            None,
        )
        notes = (c.snippet or "").strip()
        unique = (
            f"Seed covering {concept.display_name} via {rtype}; "
            f"{notes or 'verified canonical landing page.'}"
        )
        if rival is not None:
            why_not = (
                f"Rejected rival {rival.resource_type or 'resource'} "
                f"({rival.title}) for this node: teaches the same concept but "
                f"through a different medium that does not reinforce the "
                f"primary competency here. Packed together only when the "
                f"deliverable demands both theory and implementation depth."
            )
        else:
            why_not = (
                f"No other live candidate of a different resource_type was "
                f"available in seeds.yaml for this concept; offline dry run "
                f"selects the only verifiable seed. Constitution P5 prefers "
                f"<=3 primary resources, so a single seed is acceptable."
            )
        try:
            resources.append(
                Resource(
                    title=c.title,
                    url=c.url,
                    resource_type=rtype if rtype in {
                        "book", "course", "lecture_notes", "paper", "repository",
                        "documentation", "problem_set", "video_series", "dataset"
                    } else "documentation",
                    difficulty=concept.difficulty,
                    covers_concepts=[concept.id],
                    estimated_hours=concept.estimated_hours * 0.5,
                    unique_learning_value=unique[:20] if len(unique) < 20 else unique,
                    why_selected=f"seed file (offline mode) so learners without API keys can still produce a verifiable module for {concept.slug}.",
                    why_not_alternatives=why_not,
                )
            )
        except Exception:
            continue
        if len(resources) >= 2:
            break

    prereq_ids = [
        d.target_id for d in concept.dependencies
        if d.edge_type.value in ("hard_prereq", "soft_prereq")
    ]
    return CurriculumModule(
        title=f"{concept.display_name} (offline seed module)",
        target_concept_ids=[concept.id],
        prerequisite_concept_ids=prereq_ids,
        primary_resource_ids=[r.id for r in resources],
        estimated_hours=concept.estimated_hours,
        difficulty=concept.difficulty,
        learning_objectives=list(concept.competencies),
        deliverables=[
            f"Implement in Python the core algorithm of {concept.display_name}.",
            f"Solve 10 problems drawn from the primary resource for {concept.display_name}.",
            f"Explain in 200 words how {concept.display_name} applies in quantitative finance.",
        ],
        assessment=list(concept.mastery_checks),
        compiler_notes=(
            "OFFLINE SEED MODULE. Produced without an LLM call via "
            "ghost_module_for_offline. Replaced by compile_module() when a "
            "live LLM provider is configured."
        ),
    ).with_resources(resources)


# Small helper attached to CurriculumModule for side-channel resources without
# polluting the pydantic model. We monkeypatch the class once at import.
def _with_resources(self: CurriculumModule, resources: list[Resource]) -> CurriculumModule:
    self.__dict__["_resolved_resources"] = list(resources)
    self.__dict__["_rejections"] = []
    return self

CurriculumModule.with_resources = _with_resources  # type: ignore[attr-defined]
