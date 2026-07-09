"""Unit tests for the deterministic evaluator (no LLM, no network)."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from quant_os.compiler import ghost_module_for_offline, resolved_resources
from quant_os.eval import evaluate
from quant_os.retriever import Candidate, RetrievalResult, retrieve_candidates
from quant_os.schema import ConceptNode, DifficultyLevel, Resource


def _make_concept() -> ConceptNode:
    return ConceptNode(
        id=uuid4(),
        slug="eigenvalues-and-eigenvectors",
        display_name="Eigenvalues and Eigenvectors",
        domain=["mathematics", "linear_algebra"],
        aliases=["Eigenvalues"],
        estimated_hours=5.0,
        difficulty=DifficultyLevel.INTERMEDIATE,
        competencies=["Compute eigenvalues."],
        mastery_checks=["Solve 15 problems."],
        dependencies=[],
        evidence_sources=["src_mit_1806", "src_strang_ila_6e", "src_axler_ladr_4e"],
    )


def test_eval_approves_ghost_module_from_seeds():
    concept = _make_concept()
    retrieval = retrieve_candidates(
        concept,
        use_seeds=True,
        seeds_path=Path("ontology/v0.1/seeds.yaml"),
        verify=False,
    )
    module = ghost_module_for_offline(concept, retrieval)
    assert module is not None
    result = evaluate(module, concept, retrieval)
    assert result.static_checks_passed, "\n".join(result.failures)
    assert result.total_score >= 85.0
    assert result.ok


def test_eval_rejects_hallucinated_resource():
    concept = _make_concept()
    retrieval = RetrievalResult(
        concept_slug=concept.slug,
        candidates=[Candidate(
            url="https://example.com/a",
            title="A",
            source="seeds",
            resource_type="book",
            dead=False,
        )],
    )
    # Build a ghost so we have a valid module, then mutate one resource URL
    # to a value not in the live candidate list.
    module = ghost_module_for_offline(concept, retrieval)
    assert module is not None
    res = resolved_resources(module)
    res[0] = res[0].model_copy(update={"url": "https://example.com/hallucinated"})
    module.__dict__["_resolved_resources"] = res
    result = evaluate(module, concept, retrieval)
    assert not result.static_checks_passed
    assert any("not present in live" in f for f in result.failures)
    assert not result.ok


def test_eval_rejects_workload_outside_budget():
    concept = _make_concept()
    retrieval = retrieve_candidates(
        concept,
        use_seeds=True,
        seeds_path=Path("ontology/v0.1/seeds.yaml"),
        verify=False,
    )
    module = ghost_module_for_offline(concept, retrieval)
    assert module is not None
    # Forge a satisfiably-small expected hours to force the budget check off.
    forged_concept = concept.model_copy(update={"estimated_hours": 2.0})
    # Module's estimated_hours is 5.0 (from ghost), so 50% of 2.0 = 1.0 max.
    result = evaluate(module, forged_concept, retrieval)
    assert not result.static_checks_passed
    assert any("outside budget" in f for f in result.failures)
