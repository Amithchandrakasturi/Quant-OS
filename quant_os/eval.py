"""Deterministic evaluation engine for Quant OS.

The Constitution's deterministic clauses are enforced here in pure code.
An optional LLM-as-judge layer exists but is OFF by default in Phase 1:
determinism is the star. If a module fails any hard check, it is rejected
regardless of any LLM score.

Public API:
  evaluate(module, concept, retrieval) -> EvaluationResult
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

from quant_os import llm
from quant_os.retriever import Candidate, RetrievalResult
from quant_os.schema import ConceptNode, CurriculumModule, Resource


@dataclass
class EvaluationResult:
    module_id: str
    total_score: float            # 0-100
    static_checks_passed: bool
    property_scores: dict[str, float] = field(default_factory=dict)
    failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.static_checks_passed and self.total_score >= 85.0

    def summary(self) -> list[str]:
        status = "PASS" if self.ok else "FAIL"
        lines = [f"Evaluation: {status}", f"Total score: {self.total_score:.1f}/100"]
        lines.append(f"Static checks passed: {self.static_checks_passed}")
        if self.property_scores:
            lines.append("Property scores:")
            for name, val in self.property_scores.items():
                lines.append(f"  - {name}: {val:.1f}")
        if self.failures:
            lines.append("Failures:")
            lines.extend(f"  - {f}" for f in self.failures)
        if self.warnings:
            lines.append("Warnings:")
            lines.extend(f"  - {w}" for w in self.warnings)
        return lines


# ---------------------------------------------------------------------------
# Individual static checks
# ---------------------------------------------------------------------------

_ACTION_VERBS = (
    "implement", "prove", "derive", "solve", "replicate", "compute",
    "explain", "build", "write", "test", "debug", "design", "analyze",
    "benchmark", "compare", "apply", "read", "complete", "achieve", "create",
)


def _check_schema(module: CurriculumModule) -> list[str]:
    """Pydantic already validated; here we only assert internal consistency."""
    errs: list[str] = []
    if not module.primary_resource_ids:
        errs.append("module has no primary_resource_ids")
    if module.estimated_hours < 1.0:
        errs.append("module estimated_hours < 1")
    if not module.deliverables:
        errs.append("module has no deliverables")
    if not module.assessment:
        errs.append("module has no assessment")
    return errs


def _check_deliverables_are_actionable(module: CurriculumModule) -> list[str]:
    errs: list[str] = []
    for d in module.deliverables:
        if not isinstance(d, str):
            errs.append(f"non-string deliverable: {d!r}")
            continue
        token = d.strip().split(" ", 1)[0].lower().rstrip(",.;:")
        if token not in _ACTION_VERBS:
            errs.append(
                f"deliverable does not start with an action verb: {d!r} "
                f"(starts with {token!r})"
            )
    return errs


def _check_prerequisites_satisfied(
    module: CurriculumModule, concept: ConceptNode
) -> list[str]:
    errs: list[str] = []
    expected = {
        d.target_id for d in concept.dependencies
        if d.edge_type.value in ("hard_prereq", "soft_prereq")
    }
    actual = set(module.prerequisite_concept_ids)
    missing = expected - actual
    extra = actual - expected
    if missing:
        errs.append(
            f"module missing {len(missing)} declared prerequisites of concept"
        )
    if extra:
        errs.append(
            f"module declares {len(extra)} prerequisites unknown to the concept"
        )
    return errs


def _check_resource_url_liveness(
    module: CurriculumModule, retrieval: RetrievalResult
) -> tuple[list[str], list[str]]:
    """Every cited URL must be in the live candidate set."""
    errs: list[str] = []
    warns: list[str] = []
    live_urls = {str(c.url) for c in retrieval.live}
    resources: list[Resource] = module.__dict__.get("_resolved_resources", [])
    if len(resources) != len(module.primary_resource_ids):
        warns.append(
            f"resolved resources ({len(resources)}) != "
            f"primary_resource_ids ({len(module.primary_resource_ids)})"
        )
    for r in resources:
        url_str = str(r.url)
        if url_str not in live_urls:
            errs.append(
                f"resource URL not present in live candidates: {url_str} "
                "(Constitution P1 violation)"
            )
        host = urlparse(url_str).netloc.lower()
        if not host:
            errs.append(f"resource URL has no host: {url_str}")
        if not r.unique_learning_value or len(r.unique_learning_value) < 20:
            errs.append(
                f"resource {url_str} unique_learning_value < 20 chars "
                "(Constitution P4 violation)"
            )
        # Constitution P4: why_not_alternatives is REQUIRED and >=20 chars.
        # Was a warning; now a failure so the eval gate actually enforces P4.
        why = r.why_not_alternatives or ""
        if len(why) < 20:
            errs.append(
                f"resource {url_str} why_not_alternatives missing or < 20 chars "
                "(Constitution P4 violation)"
            )
    return errs, warns


def _check_duplicate_urls(module: CurriculumModule) -> list[str]:
    errs: list[str] = []
    resources: list[Resource] = module.__dict__.get("_resolved_resources", [])
    seen: dict[str, int] = {}
    for r in resources:
        url_str = str(r.url)
        seen[url_str] = seen.get(url_str, 0) + 1
    for url, count in seen.items():
        if count > 1:
            errs.append(f"duplicate resource URL: {url} appears {count} times")
    return errs


def _check_resource_type_concentration(
    module: CurriculumModule, concept: ConceptNode
) -> list[str]:
    """Constitution P5: one primary per concept. Warn if >3 resources or
    if all of them share the same resource_type (no facet diversity).
    """
    warns: list[str] = []
    resources: list[Resource] = module.__dict__.get("_resolved_resources", [])
    if len(resources) > 3:
        warns.append(
            f"module has {len(resources)} resources; Constitution P5 prefers <=3"
        )
    types = {r.resource_type for r in resources}
    if len(resources) > 1 and len(types) == 1:
        warns.append(
            "all module resources share the same resource_type - likely overlap"
        )
    return warns


def _check_workload(module: CurriculumModule, concept: ConceptNode) -> list[str]:
    """Hard gate: module total hours within +-50% of concept.estimated_hours."""
    errs: list[str] = []
    lo, hi = concept.estimated_hours * 0.5, concept.estimated_hours * 1.5
    if not (lo <= module.estimated_hours <= hi):
        errs.append(
            f"module estimated_hours {module.estimated_hours} outside "
            f"budget [{lo}, {hi}] (concept allows {concept.estimated_hours})"
        )
    return errs


def _check_difficulty_alignment(
    module: CurriculumModule, concept: ConceptNode
) -> list[str]:
    errs: list[str] = []
    if module.difficulty != concept.difficulty:
        errs.append(
            f"module difficulty {module.difficulty.value} != concept "
            f"difficulty {concept.difficulty.value} with no schema migration"
        )
    return errs


def _check_rejections_clean(module: CurriculumModule) -> list[str]:
    """If the compiler rejected candidates during coercion, surface them."""
    warns: list[str] = []
    rejected = module.__dict__.get("_rejections", [])
    if rejected:
        warns.append(f"compiler rejected {len(rejected)} candidates during coercion")
    return warns


# ---------------------------------------------------------------------------
# Property scoring (deterministic)
# ---------------------------------------------------------------------------

def _score_property(name: str, failures: int, weight: int) -> tuple[str, float]:
    """Return (name, score) where score is weight applied with penalty."""
    return name, max(0.0, weight - 5.0 * failures)


def evaluate(
    module: CurriculumModule,
    concept: ConceptNode,
    retrieval: RetrievalResult,
) -> EvaluationResult:
    failures: list[str] = []
    warnings: list[str] = []

    failures.extend(_check_schema(module))
    failures.extend(_check_deliverables_are_actionable(module))
    failures.extend(_check_prerequisites_satisfied(module, concept))
    errs_url, warns_url = _check_resource_url_liveness(module, retrieval)
    failures.extend(errs_url)
    warnings.extend(warns_url)
    failures.extend(_check_duplicate_urls(module))
    warnings.extend(_check_resource_type_concentration(module, concept))
    failures.extend(_check_workload(module, concept))
    failures.extend(_check_difficulty_alignment(module, concept))
    warnings.extend(_check_rejections_clean(module))

    static_ok = not failures

    # Property scores mirror evaluation/rubrics.yaml Phase 1 weights.
    # Each property is scored as its weight minus a per-failure penalty,
    # floored at zero.
    property_scores: dict[str, float] = {}

    prereq_failures = _check_prerequisites_satisfied(module, concept)
    property_scores["prerequisite_satisfaction"] = max(
        0.0, 20.0 - 10.0 * len(prereq_failures)
    )

    url_failures = [f for f in failures if "URL" in f or "live" in f or "P4" in f]
    property_scores["resource_verifiability"] = max(
        0.0, 20.0 - 10.0 * len(url_failures)
    )

    workload_failures = _check_workload(module, concept)
    property_scores["workload_feasibility"] = (
        15.0 if not workload_failures else max(0.0, 15.0 - 15.0)
    )

    dup_failures = _check_duplicate_urls(module)
    property_scores["duplicate_resource_penalty"] = (
        10.0 if not dup_failures else 0.0
    )

    deliverable_failures = _check_deliverables_are_actionable(module)
    property_scores["concrete_deliverables"] = max(
        0.0, 15.0 - 15.0 * (1 if deliverable_failures else 0)
    )

    diff_failures = _check_difficulty_alignment(module, concept)
    property_scores["difficulty_progression"] = (
        10.0 if not diff_failures else 0.0
    )

    if any("overlap" in w or "rejected" in w for w in warnings):
        property_scores["curriculum_coherence"] = 5.0
    else:
        property_scores["curriculum_coherence"] = 10.0

    total = sum(property_scores.values())
    if not static_ok:
        total = min(total, 40.0)

    return EvaluationResult(
        module_id=str(module.id),
        total_score=round(total, 2),
        static_checks_passed=static_ok,
        property_scores=property_scores,
        failures=failures,
        warnings=warnings,
        metadata={
            "live_candidates": len(retrieval.live),
            "concept_slug": concept.slug,
        },
    )


# ---------------------------------------------------------------------------
# Optional LLM-as-judge (OFF by default in Phase 1)
# ---------------------------------------------------------------------------

LLM_RUBRIC_DISABLED = "LLM judge intentionally disabled in Phase 1; determinism first."


def llm_judge(
    module: CurriculumModule, concept: ConceptNode, *, enabled: bool = False
) -> dict[str, float] | None:
    if not enabled:
        return None
    system = (
        "You are the Quant OS Critic. Score the curriculum module against the "
        "rubric. Return JSON only."
    )
    user = (
        f"Concept: {concept.display_name}\n"
        f"Module difficulty: {module.difficulty.value}\n"
        f"Deliverables: {module.deliverables}\n"
        "Rubric (0-10 each): pedagogical_clarity, "
        "rigor_advancement, realism_of_hours, "
        "resource_reputation, deliverable_gradability.\n"
        "Return JSON: {\"scores\": {\"pedagogical_clarity\": 0, ...}}"
    )
    raw = llm.chat_json(system=system, user=user, schema_hint="{\"scores\": {string: number}}")
    if isinstance(raw, dict) and "scores" in raw:
        return {k: float(v) for k, v in raw["scores"].items()}
    return None
