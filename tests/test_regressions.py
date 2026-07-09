"""Phase B4 regression runner tests."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest
import yaml

from scripts.run_regressions import run_one, _load_golden


def test_shipped_golden_suite_all_passes(tmp_path: Path) -> None:
    # Use the real golden dir + real ontology.
    cases = _load_golden(Path("evaluation/golden"))
    assert len(cases) >= 3
    for cas in cases:
        ok, failures = run_one(cas, Path("ontology/v0.1"))
        assert ok, f"regression on {cas['slug']}:\n  - " + "\n  - ".join(failures)


def test_regression_runner_catches_score_drop(tmp_path: Path) -> None:
    cas = {
        "slug": "eigenvalues-and-eigenvectors",
        "min_total_score": 999.0,  # impossibly high
        "required_property_scores": {},
    }
    ok, failures = run_one(cas, Path("ontology/v0.1"))
    assert not ok
    assert any("below required" in f for f in failures)


def test_regression_runner_catches_missing_concept(tmp_path: Path) -> None:
    cas = {"slug": "not-a-real-concept", "min_total_score": 0}
    ok, failures = run_one(cas, Path("ontology/v0.1"))
    assert not ok
    assert any("not in ontology" in f for f in failures)


def test_regression_runner_catches_property_regression(tmp_path: Path) -> None:
    cas = {
        "slug": "eigenvalues-and-eigenvectors",
        "min_total_score": 0,
        "required_property_scores": {"prerequisite_satisfaction": 999.0},
    }
    ok, failures = run_one(cas, Path("ontology/v0.1"))
    assert not ok
    assert any("prerequisite_satisfaction" in f for f in failures)
