"""Ontology loading and deterministic validation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

import networkx as nx
import yaml

from quant_os.schema import ConceptNode, EvidenceSource


@dataclass(frozen=True)
class OntologyValidationReport:
    source_count: int
    concept_count: int
    edge_count: int
    errors: list[str]
    warnings: list[str]

    @property
    def ok(self) -> bool:
        return not self.errors

    def lines(self) -> list[str]:
        status = "PASS" if self.ok else "FAIL"
        lines = [
            f"Ontology validation: {status}",
            f"Sources: {self.source_count}",
            f"Concepts: {self.concept_count}",
            f"Edges: {self.edge_count}",
        ]
        if self.errors:
            lines.append("Errors:")
            lines.extend(f"  - {error}" for error in self.errors)
        if self.warnings:
            lines.append("Warnings:")
            lines.extend(f"  - {warning}" for warning in self.warnings)
        return lines


def _load_yaml(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def load_sources(ontology_dir: Path) -> dict[str, EvidenceSource]:
    raw = _load_yaml(ontology_dir / "sources.yaml")
    sources = [EvidenceSource.model_validate(item) for item in raw.get("sources", [])]
    return {source.id: source for source in sources}


def load_concepts(ontology_dir: Path) -> list[ConceptNode]:
    raw = _load_yaml(ontology_dir / "concepts.yaml")
    return [ConceptNode.model_validate(item) for item in raw.get("concepts", [])]


def validate_ontology(ontology_dir: Path) -> OntologyValidationReport:
    sources = load_sources(ontology_dir)
    concepts = load_concepts(ontology_dir)

    errors: list[str] = []
    warnings: list[str] = []

    concept_by_id: dict[UUID, ConceptNode] = {}
    concept_by_slug: dict[str, ConceptNode] = {}
    alias_owner: dict[str, str] = {}

    for concept in concepts:
        if concept.id in concept_by_id:
            errors.append(f"duplicate concept id: {concept.id}")
        concept_by_id[concept.id] = concept

        if concept.slug in concept_by_slug:
            errors.append(f"duplicate concept slug: {concept.slug}")
        concept_by_slug[concept.slug] = concept

        for alias in concept.aliases:
            normalized_alias = alias.casefold()
            if normalized_alias in alias_owner:
                errors.append(
                    f"duplicate alias '{alias}' used by {alias_owner[normalized_alias]} and {concept.slug}"
                )
            alias_owner[normalized_alias] = concept.slug

        missing_sources = sorted(set(concept.evidence_sources) - set(sources))
        for source_id in missing_sources:
            errors.append(f"{concept.slug} references missing evidence source {source_id}")

    graph = nx.DiGraph()
    for concept in concepts:
        graph.add_node(str(concept.id), slug=concept.slug)

    edge_count = 0
    for concept in concepts:
        for dependency in concept.dependencies:
            edge_count += 1
            target = concept_by_id.get(dependency.target_id)
            if target is None:
                errors.append(
                    f"{concept.slug} has dependency on missing concept id {dependency.target_id}"
                )
                continue
            if dependency.target_slug and dependency.target_slug != target.slug:
                errors.append(
                    f"{concept.slug} dependency target_slug '{dependency.target_slug}' "
                    f"does not match target id slug '{target.slug}'"
                )
            graph.add_edge(
                str(dependency.target_id),
                str(concept.id),
                edge_type=dependency.edge_type.value,
            )

    try:
        cycle = nx.find_cycle(graph)
    except nx.NetworkXNoCycle:
        cycle = []
    if cycle:
        formatted_cycle = " -> ".join(
            graph.nodes[node_id].get("slug", node_id) for node_id, _ in cycle
        )
        errors.append(f"dependency cycle detected: {formatted_cycle}")

    if concepts:
        weak_components = list(nx.weakly_connected_components(graph))
        if len(weak_components) > 1:
            warnings.append(f"ontology has {len(weak_components)} disconnected components")

        roots = [node for node in graph.nodes if graph.in_degree(node) == 0]
        if not roots:
            errors.append("ontology has no root concepts")

    return OntologyValidationReport(
        source_count=len(sources),
        concept_count=len(concepts),
        edge_count=edge_count,
        errors=errors,
        warnings=warnings,
    )
