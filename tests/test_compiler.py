"""Unit tests for the compiler coercion layer (no LLM call)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from quant_os.compiler import (
    _coerce_module,
    ghost_module_for_offline,
    resolved_resources,
)
from quant_os.retriever import Candidate, RetrievalResult
from quant_os.retriever import retrieve_candidates
from quant_os.schema import ConceptNode, DifficultyLevel
from pathlib import Path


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


def _live_candidates() -> list[Candidate]:
    return [
        Candidate(url="https://example.com/a", title="Book A", source="seeds",
                  resource_type="book", dead=False),
        Candidate(url="https://example.com/b", title="Repo B", source="seeds",
                  resource_type="repository", dead=False),
    ]


def test_coerce_rejects_hallucinated_url():
    concept = _make_concept()
    retrieval = RetrievalResult(concept_slug=concept.slug,
                                candidates=_live_candidates())
    raw = {
        "module_title": "Bad Module",
        "difficulty": "intermediate",
        "learning_objectives": ["X"],
        "deliverables": ["Implement something."],
        "assessment": ["Solve 5 problems."],
        "primary_resources": [
            {
                "title": "Phantom Book",
                "url": "https://totally-fake.example.invalid/x",
                "resource_type": "book",
                "difficulty": "intermediate",
                "estimated_hours": 2.0,
                "unique_learning_value": "Cannot trust this URL.",
                "why_selected": "",
                "why_not_alternatives": "",
            }
        ],
        "estimated_hours": 5.0,
        "compiler_notes": "",
    }
    with pytest.raises(ValueError, match="not in live candidate list"):
        _coerce_module(raw, concept, retrieval.live)


def test_coerce_rejects_weak_deliverables():
    concept = _make_concept()
    retrieval = RetrievalResult(concept_slug=concept.slug,
                                candidates=_live_candidates())
    raw = {
        "module_title": "Weak Module",
        "difficulty": "intermediate",
        "learning_objectives": ["X"],
        "deliverables": ["Read chapter 4"],  # no action verb
        "assessment": ["Solve 5 problems."],
        "primary_resources": [
            {
                "title": "Book A",
                "url": "https://example.com/a",
                "resource_type": "book",
                "difficulty": "intermediate",
                "estimated_hours": 2.0,
                "unique_learning_value": "long enough justification here.",
                "why_selected": "x",
                # Constitution P4 now requires >=20 chars; the test still
                # targets the weak-deliverable path, so pass P4 cleanly.
                "why_not_alternatives": "Axler is proof-oriented and rejected here because the deliverable is computational, not proof-graded.",
            }
        ],
        "estimated_hours": 5.0,
        "compiler_notes": "",
    }
    with pytest.raises(ValueError, match="must each start with an action verb"):
        _coerce_module(raw, concept, retrieval.live)


def test_ghost_module_offline_uses_seeds():
    concept = _make_concept()
    retrieval = retrieve_candidates(
        concept,
        use_seeds=True,
        seeds_path=Path("ontology/v0.1/seeds.yaml"),
        verify=False,
    )
    module = ghost_module_for_offline(concept, retrieval)
    assert module is not None
    assert module.target_concept_ids == [concept.id]
    assert module.difficulty == concept.difficulty
    assert all(d.split(" ", 1)[0].lower().rstrip(",.;:") in (
        "implement", "solve", "explain"
    ) for d in module.deliverables)
    res = resolved_resources(module)
    assert 1 <= len(res) <= 2
    assert all(not str(r.url).startswith("https://totally-fake") for r in res)


def test_ghost_returns_none_when_no_live_candidates():
    concept = _make_concept()
    retrieval = RetrievalResult(concept_slug=concept.slug, candidates=[])
    assert ghost_module_for_offline(concept, retrieval) is None
