"""Phase B1 retriever tests.

These exercise the live Google Custom Search path. They are SKIPPED in CI
by default because they need real GOOGLE_API_KEY/GOOGLE_CSE_ID env vars and
network access. Set them in your .env to run end-to-end:

    QUANTOS_RUN_LIVE_NETWORK=1 python -m pytest tests/test_retriever_live.py
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from quant_os.retriever import retrieve_candidates
from quant_os.schema import ConceptNode, DifficultyLevel
from uuid import uuid4

_LIVE = os.getenv("QUANTOS_RUN_LIVE_NETWORK", "") == "1"
_HAS_KEYS = bool(os.getenv("GOOGLE_API_KEY")) and bool(os.getenv("GOOGLE_CSE_ID"))


@pytest.mark.skipif(not (_LIVE and _HAS_KEYS),
                    reason="requires QUANTOS_RUN_LIVE_NETWORK=1 + GOOGLE_API_KEY/GOOGLE_CSE_ID")
def test_google_cse_returns_live_candidates_for_eigenvalues() -> None:
    concept = ConceptNode(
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
    result = retrieve_candidates(concept, use_seeds=False, verify=True)
    assert result.candidates, "Google CSE returned 0 candidates"
    live = result.live
    assert live, "all candidates failed HTTP probe"
    titles = " ".join(c.title.lower() for c in live)
    # The retriever queries both academic and applied variants; at least one
    # candidate should mention linear algebra or eigenvalues by name.
    assert "eigen" in titles or "linear algebra" in titles


def test_refresh_seeds_module_importable() -> None:
    # Smoke: the refresh script imports cleanly even when not run.
    from scripts.refresh_seeds import refresh, _probe  # noqa: F401
