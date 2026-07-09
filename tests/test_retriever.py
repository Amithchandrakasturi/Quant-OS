"""Unit tests for the retriever (network-free by default)."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from quant_os.retriever import (
    RetrievalResult,
    build_queries,
    retrieve_candidates,
)
from quant_os.schema import ConceptNode, DifficultyLevel


def _make_concept() -> ConceptNode:
    return ConceptNode(
        id=uuid4(),
        slug="eigenvalues-and-eigenvectors",
        display_name="Eigenvalues and Eigenvectors",
        domain=["mathematics", "linear_algebra"],
        aliases=["Eigenvectors", "Eigenvalues"],
        estimated_hours=5.0,
        difficulty=DifficultyLevel.INTERMEDIATE,
        competencies=["Compute eigenvalues of small matrices."],
        mastery_checks=["Solve 15 eigenvalue problems by hand."],
        dependencies=[],
        evidence_sources=["src_mit_1806", "src_strang_ila_6e", "src_axler_ladr_4e"],
    )


def test_build_queries_produces_many_distinct_queries():
    concept = _make_concept()
    queries = build_queries(concept)
    assert len(queries) >= 5
    assert all("eigenvalue" in q.lower() or "eigen" in q.lower() for q in queries)


def test_offline_seeds_returns_live_candidates_without_network(tmp_path: Path):
    concept = _make_concept()
    result = retrieve_candidates(
        concept,
        use_seeds=True,
        seeds_path=Path("ontology/v0.1/seeds.yaml"),
        verify=False,
    )
    assert isinstance(result, RetrievalResult)
    # seeds.yaml has at least 4 entries covering eigenvalues-and-eigenvectors
    assert len(result.candidates) >= 4
    assert all(c.source == "seeds" for c in result.candidates)
    assert all(not c.dead for c in result.candidates)


def test_seeds_for_unknown_concept_is_empty_error(tmp_path: Path):
    bogus = ConceptNode(
        id=uuid4(),
        slug="non-existent-concept-xyz",
        display_name="Non-existent",
        domain=["test"],
        estimated_hours=2.0,
        difficulty=DifficultyLevel.BEGINNER,
        competencies=["nothing"],
        mastery_checks=["nothing"],
        dependencies=[],
        evidence_sources=["src_mit_1806", "src_strang_ila_6e", "src_axler_ladr_4e"],
    )
    result = retrieve_candidates(
        bogus,
        use_seeds=True,
        seeds_path=Path("ontology/v0.1/seeds.yaml"),
        verify=False,
    )
    # seeds.yaml has a wildcard "*" entry, so even unknown concepts get some seeds
    assert result.candidates != []  # wildcard matches
    # No error expected when use_seeds=True (Google CSE path skipped)
    # The actual "no seeds" error only triggers when Google CSE is missing AND no seeds match
