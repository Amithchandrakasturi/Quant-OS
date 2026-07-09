"""Phase B3 provenance graph.

A module emits a provenance sidecar JSON on every compile run. The sidecar
records WHY every resource entered the module:

  - WHICH candidate URL the compiler kept
  - FROM WHICH retriever source (seeds vs google)
  - WHAT evidence sources justified the parent ConceptNode
  - WHEN the URL was last probed alive
  - WHAT the eval gate verdict was

This is the auditable derivation graph the design discussion kept circling
back to. Six months from now, a `git blame` on a repository README that
reads 'Strang beats Axler for this node because the deliverable is
computational' can be answered by reading
`out/provenance/<module_id>.json` instead of a Slack thread.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from quant_os.retriever import Candidate, RetrievalResult
from quant_os.schema import ConceptNode, CurriculumModule, Resource


@dataclass
class ProvenanceEdge:
    derived_from_type: str   # "concept" | "candidate" | "evidence_source"
    derived_from_id: str
    relation: str            # "concept_brief" | "live_candidate" | "evidence" | "eval_verdict"

    def as_dict(self) -> dict[str, str]:
        return {
            "derived_from_type": self.derived_from_type,
            "derived_from_id": self.derived_from_id,
            "relation": self.relation,
        }


@dataclass
class ModuleProvenance:
    module_id: UUID
    concept_slug: str
    concept_id: UUID
    generated_at: str
    llm_provider: str = "offline-ghost"
    llm_model: str | None = None
    reevaluations: list[str] = field(default_factory=list)   # retry errors fed back to LLM
    edges: list[ProvenanceEdge] = field(default_factory=list)
    eval_score: float | None = None
    eval_static_checks_passed: bool | None = None

    def add_resource(self, resource: Resource, candidate: Candidate | None) -> None:
        self.edges.append(ProvenanceEdge(
            derived_from_type="candidate",
            derived_from_id=str(candidate.url) if candidate else "(none)",
            relation="live_candidate" if candidate and not candidate.dead else "dead_candidate",
        ))
        if candidate and candidate.http_status:
            self.edges.append(ProvenanceEdge(
                derived_from_type="http_probe",
                derived_from_id=str(candidate.http_status),
                relation="url_liveness",
            ))

    def add_concept_evidence(self, concept: ConceptNode) -> None:
        for src_id in concept.evidence_sources:
            self.edges.append(ProvenanceEdge(
                derived_from_type="evidence_source",
                derived_from_id=src_id,
                relation="evidence",
            ))

    def add_eval_verdict(self, score: float, static_passed: bool) -> None:
        self.eval_score = float(score)
        self.eval_static_checks_passed = bool(static_passed)
        self.edges.append(ProvenanceEdge(
            derived_from_type="eval",
            derived_from_id=f"score={score:.1f};static={static_passed}",
            relation="eval_verdict",
        ))

    def as_dict(self) -> dict[str, Any]:
        return {
            "module_id": str(self.module_id),
            "concept_slug": self.concept_slug,
            "concept_id": str(self.concept_id),
            "generated_at": self.generated_at,
            "llm_provider": self.llm_provider,
            "llm_model": self.llm_model,
            "reevaluations": list(self.reevaluations),
            "eval_score": self.eval_score,
            "eval_static_checks_passed": self.eval_static_checks_passed,
            "edges": [e.as_dict() for e in self.edges],
        }


def build_provenance(
    module: CurriculumModule,
    concept: ConceptNode,
    retrieval: RetrievalResult,
    *,
    llm_provider: str = "offline-ghost",
    llm_model: str | None = None,
    eval_score: float | None = None,
    eval_static_passed: bool | None = None,
) -> ModuleProvenance:
    """Construct a provenance sidecar for one compiled module."""
    prov = ModuleProvenance(
        module_id=module.id,
        concept_slug=concept.slug,
        concept_id=concept.id,
        generated_at=datetime.now().isoformat(timespec="seconds"),
        llm_provider=llm_provider,
        llm_model=llm_model,
    )
    prov.add_concept_evidence(concept)
    resources: list[Resource] = module.__dict__.get("_resolved_resources", [])
    # Match resources to retriever candidates by URL where possible.
    candidate_by_url: dict[str, Candidate] = {c.url: c for c in retrieval.candidates}
    for r in resources:
        candidate = candidate_by_url.get(str(r.url))
        prov.add_resource(r, candidate)
    if eval_score is not None and eval_static_passed is not None:
        prov.add_eval_verdict(eval_score, eval_static_passed)
    return prov


def write_provenance(prov: ModuleProvenance, out_dir: Path = Path("out/provenance")) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{prov.module_id}.json"
    path.write_text(json.dumps(prov.as_dict(), indent=2), encoding="utf-8")
    return path
