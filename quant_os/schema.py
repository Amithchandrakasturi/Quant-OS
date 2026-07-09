"""Typed data contracts for Quant OS.

These models are the source of truth for ontology nodes, resources, generated
curriculum modules, and evaluation outputs. LLM-facing code should produce and
consume these models instead of free-form markdown.
"""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, HttpUrl, field_validator, model_validator


class EdgeType(str, Enum):
    HARD_PREREQ = "hard_prereq"
    SOFT_PREREQ = "soft_prereq"
    CONTEXTUAL = "contextual"
    REFERENCE = "reference"


class SourceType(str, Enum):
    TEXTBOOK = "textbook"
    UNIVERSITY_COURSE = "university_course"
    PROFESSIONAL_PROGRAM = "professional_program"
    RESEARCH_SURVEY = "research_survey"
    INDUSTRY_EXPECTATION = "industry_expectation"
    PAPER = "paper"
    REPOSITORY = "repository"
    DOCUMENTATION = "documentation"


class ResourceType(str, Enum):
    BOOK = "book"
    COURSE = "course"
    LECTURE_NOTES = "lecture_notes"
    PAPER = "paper"
    REPOSITORY = "repository"
    DOCUMENTATION = "documentation"
    PROBLEM_SET = "problem_set"
    VIDEO_SERIES = "video_series"
    DATASET = "dataset"


class DifficultyLevel(str, Enum):
    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"
    GRADUATE = "graduate"
    RESEARCH = "research"


class EvidenceSource(BaseModel):
    id: str = Field(..., pattern=r"^src_[a-z0-9_]+$")
    title: str
    source_type: SourceType
    author_or_org: str
    url: HttpUrl | None = None
    last_verified: date | None = None
    notes: str | None = None


class DependencyEdge(BaseModel):
    target_id: UUID
    edge_type: EdgeType
    justification: str = Field(..., min_length=10)
    target_slug: str | None = Field(
        None,
        description="Authoring aid only. Validator checks it against target_id.",
    )

    @field_validator("target_slug")
    @classmethod
    def validate_target_slug(cls, value: str | None) -> str | None:
        if value is None:
            return value
        if value != value.lower() or " " in value:
            raise ValueError("target_slug must be lowercase kebab-case")
        return value


class ConceptNode(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    slug: str = Field(..., pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    display_name: str
    domain: list[str] = Field(..., min_length=1)
    aliases: list[str] = Field(default_factory=list)
    estimated_hours: float = Field(..., ge=2.0, le=5.0)
    difficulty: DifficultyLevel
    competencies: list[str] = Field(..., min_length=1)
    mastery_checks: list[str] = Field(..., min_length=1)
    dependencies: list[DependencyEdge] = Field(default_factory=list)
    is_core: bool = True
    is_emerging: bool = False
    evidence_sources: list[str] = Field(..., min_length=1)

    @field_validator("domain")
    @classmethod
    def validate_domain(cls, values: list[str]) -> list[str]:
        for value in values:
            if value != value.lower() or " " in value:
                raise ValueError("domain values must be lowercase snake/kebab tokens")
        return values

    @field_validator("aliases")
    @classmethod
    def validate_aliases(cls, values: list[str]) -> list[str]:
        normalized = [value.strip() for value in values]
        if len({value.lower() for value in normalized}) != len(normalized):
            raise ValueError("aliases must be unique ignoring case")
        return normalized

    @model_validator(mode="after")
    def validate_core_evidence(self) -> "ConceptNode":
        if not self.is_core and not self.is_emerging:
            raise ValueError("a concept must be core, emerging, or both")
        if self.is_core and len(set(self.evidence_sources)) < 3:
            raise ValueError("core concepts require at least three evidence sources")
        return self


class Resource(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    title: str
    resource_type: ResourceType
    url: HttpUrl | None = None
    difficulty: DifficultyLevel
    covers_concepts: list[UUID] = Field(..., min_length=1)
    estimated_hours: float = Field(..., ge=0.25)
    unique_learning_value: str = Field(..., min_length=20)
    why_selected: str | None = None
    # Constitution P4: every recommendation must answer "why not another".
    # Required at construction so pydantic itself rejects unjustified resources;
    # the eval gate treats violations as failures, not warnings.
    why_not_alternatives: str = Field(..., min_length=20)
    overlap_hash: str | None = None
    evidence_sources: list[str] = Field(default_factory=list)


class CurricularArtifactKind(str, Enum):
    """Phases 10-15 of the design discussion: things a module produces that
    are NOT concept nodes. Splitting these out keeps ``ConceptNode`` clean
    (one assessable concept) while still typing the rest of the .md benchmarks.
    """

    PROJECT = "project"
    PORTFOLIO_ARTIFACT = "portfolio_artifact"
    COMPETITION_MILESTONE = "competition_milestone"
    READING = "reading"


class ProjectSize(str, Enum):
    SMALL = "small"
    MEDIUM = "medium"
    LARGE = "large"
    RESEARCH = "research"
    PRODUCTION = "production"


class Project(BaseModel):
    """Per-module deliverable, sized from small to production (.md sec. 13)."""

    id: UUID = Field(default_factory=uuid4)
    title: str
    size: ProjectSize
    concept_ids: list[UUID] = Field(..., min_length=1)
    description: str = Field(..., min_length=20)
    deliverable: str = Field(..., description="Concrete, verifiable end-state.")
    estimated_hours: float = Field(..., ge=0.25)


class PortfolioArtifact(BaseModel):
    """Year-scale build artefacts (.md sec. 14): trading engine, backtester,
    optimisation framework, ML framework, etc.
    """

    id: UUID = Field(default_factory=uuid4)
    title: str
    artifact_kind: str = Field(..., description="trading_engine | backtester | optimiser | ml_framework | ...")
    repo_url: str | None = None
    concept_ids: list[UUID] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(..., min_length=1)


class CompetitionMilestone(BaseModel):
    """Per-semester competitive-programming targets (.md sec. 11). Verifiable
    by the platform's own rating history.
    """

    id: UUID = Field(default_factory=uuid4)
    platform: str = Field(..., description="Codeforces | LeetCode | AtCoder | Kaggle | ...")
    target_metric: str = Field(..., description="rating | problems_solved | medal | contest_count")
    target_value: str
    deadline_weeks: int = Field(..., ge=1, le=52)
    concept_ids: list[UUID] = Field(default_factory=list)


class Reading(BaseModel):
    """Per-module reading list (.md sec. 16). Split by medium so the compiler
    can target books vs papers vs docs without conflating them.
    """

    id: UUID = Field(default_factory=uuid4)
    primary_books: list[str] = Field(default_factory=list)
    classic_papers: list[str] = Field(default_factory=list)
    modern_papers: list[str] = Field(default_factory=list)
    lecture_notes: list[str] = Field(default_factory=list)
    engineering_blogs: list[str] = Field(default_factory=list)
    official_documentation: list[str] = Field(default_factory=list)
    notes: str | None = None


class CurriculumModule(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    title: str
    target_concept_ids: list[UUID] = Field(..., min_length=1)
    prerequisite_concept_ids: list[UUID] = Field(default_factory=list)
    primary_resource_ids: list[UUID] = Field(..., min_length=1)
    estimated_hours: float = Field(..., ge=1.0)
    difficulty: DifficultyLevel
    learning_objectives: list[str] = Field(..., min_length=1)
    deliverables: list[str] = Field(..., min_length=1)
    assessment: list[str] = Field(..., min_length=1)
    compiler_notes: str | None = None

    # Phase B6 links to the new benchmark models. All optional: pre-B6
    # concept.yaml keeps validating without them, and offline-ghost modules
    # produce them only when the LLM (or a future scheduler) emits them.
    project_ids: list[UUID] = Field(default_factory=list)
    reading_list_id: UUID | None = None
    competition_milestone_ids: list[UUID] = Field(default_factory=list)


class EvaluationScore(BaseModel):
    module_id: UUID
    total_score: float = Field(..., ge=0, le=100)
    static_checks_passed: bool
    property_scores: dict[str, float] = Field(default_factory=dict)
    failures: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
