"""Phase B3 provenance graph tests."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

from quant_os.compiler import ghost_module_for_offline, resolved_resources
from quant_os.provenance import build_provenance, write_provenance
from quant_os.retriever import Candidate, RetrievalResult, retrieve_candidates
from quant_os.schema import ConceptNode, DifficultyLevel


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
        evidence_sources=["src_mit_1806", "src_strang_ila_6e", "src_axler_ladr_4e", "src_trefethen_bau_nla"],
    )


def test_provenance_records_evidence_and_candidates(tmp_path: Path) -> None:
    concept = _make_concept()
    retrieval = retrieve_candidates(
        concept,
        use_seeds=True,
        seeds_path=Path("ontology/v0.1/seeds.yaml"),
        verify=False,
    )
    module = ghost_module_for_offline(concept, retrieval)
    assert module is not None
    prov = build_provenance(module, concept, retrieval,
                             llm_provider="offline-ghost",
                             eval_score=100.0,
                             eval_static_passed=True)
    edge_kinds = {(e.derived_from_type, e.relation) for e in prov.edges}
    assert ("evidence_source", "evidence") in edge_kinds
    assert ("candidate", "live_candidate") in edge_kinds
    assert ("eval", "eval_verdict") in edge_kinds
    # At least one piece of evidence recorded per evidence_source.
    evidence_ids = [e.derived_from_id for e in prov.edges if e.derived_from_type == "evidence_source"]
    assert set(evidence_ids) >= {"src_mit_1806", "src_strang_ila_6e", "src_axler_ladr_4e"}
    # And it must be a stable sidecar JSON when written.
    path = write_provenance(prov, out_dir=tmp_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["concept_slug"] == "eigenvalues-and-eigenvectors"
    assert payload["eval_score"] == 100.0
    assert payload["eval_static_checks_passed"] is True


def test_provenance_distinguishes_live_from_dead_candidates() -> None:
    concept = _make_concept()
    retrieval = RetrievalResult(
        concept_slug=concept.slug,
        candidates=[
            Candidate(url="https://example.com/live", title="L", source="seeds",
                      resource_type="book", dead=False, http_status=200),
            Candidate(url="https://example.com/dead", title="D", source="seeds",
                      resource_type="book", dead=True, http_status=None),
        ],
    )
    module = ghost_module_for_offline(concept, retrieval)
    assert module is not None
    prov = build_provenance(module, concept, retrieval)
    relations = {e.relation for e in prov.edges}
    assert "live_candidate" in relations
