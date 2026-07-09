"""Phase B6 schema tests for new benchmark models."""

from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from quant_os.schema import (
    CompetitionMilestone,
    PortfolioArtifact,
    Project,
    ProjectSize,
    Reading,
)


def test_project_round_trips_via_size_enum() -> None:
    p = Project(
        title="Build a low-latency options pricer",
        size=ProjectSize.PRODUCTION,
        concept_ids=[uuid4()],
        description="Implement Black-Scholes in C++ with no heap allocations",
        deliverable="Repo with benchmark < 1us per option, tests cover greeks",
        estimated_hours=20.0,
    )
    raw = p.model_dump(mode="json")
    assert raw["size"] == "production"
    again = Project.model_validate(raw)
    assert again.size is ProjectSize.PRODUCTION


def test_project_rejects_short_description() -> None:
    with pytest.raises(ValidationError):
        Project(
            title="x",
            size=ProjectSize.SMALL,
            concept_ids=[uuid4()],
            description="too short",
            deliverable="something",
            estimated_hours=1.0,
        )


def test_portfolio_artifact_acceptance_criteria_required() -> None:
    with pytest.raises(ValidationError):
        PortfolioArtifact(
            title="Backtester",
            artifact_kind="backtester",
            concept_ids=[],
            acceptance_criteria=[],
        )
    a = PortfolioArtifact(
        title="Backtester",
        artifact_kind="backtester",
        concept_ids=[uuid4()],
        acceptance_criteria=["Process 10y SPX bars in <60s without look-ahead bias"],
    )
    assert a.acceptance_criteria


def test_competition_milestone_bounds_deadline_weeks() -> None:
    valid = CompetitionMilestone(
        platform="Codeforces", target_metric="rating", target_value="1600",
        deadline_weeks=12,
    )
    assert valid.deadline_weeks == 12
    with pytest.raises(ValidationError):
        CompetitionMilestone(
            platform="Codeforces", target_metric="rating", target_value="1600",
            deadline_weeks=0,
        )
    with pytest.raises(ValidationError):
        CompetitionMilestone(
            platform="Codeforces", target_metric="rating", target_value="1600",
            deadline_weeks=99,
        )


def test_reading_lists_default_empty() -> None:
    r = Reading()
    assert r.primary_books == []
    r2 = Reading(
        primary_books=["Hull, Options Futures and Other Derivatives, 11e"],
        classic_papers=["Markowitz 1952"],
        modern_papers=[],
        lecture_notes=["MIT 18.06 chapters 1-3"],
    )
    raw = r2.model_dump(mode="json")
    assert "Markowitz 1952" in raw["classic_papers"]


def test_curriculum_module_accepts_optional_project_links() -> None:
    from quant_os.schema import CurriculumModule, DifficultyLevel
    project_id = uuid4()
    reading_id = uuid4()
    m = CurriculumModule(
        title="Eigenvalues capstone",
        target_concept_ids=[uuid4()],
        primary_resource_ids=[uuid4()],
        estimated_hours=5.0,
        difficulty=DifficultyLevel.INTERMEDIATE,
        learning_objectives=["Compute eigenvalues."],
        deliverables=["Implement numpy.linalg.eig from scratch"],
        assessment=["Solve 15 problems"],
        project_ids=[project_id],
        reading_list_id=reading_id,
    )
    assert m.project_ids == [project_id]
    assert m.reading_list_id == reading_id
