"""Phase A2 provenance tests for seeds.yaml."""

from __future__ import annotations

from pathlib import Path

from scripts.validate_seeds import validate


def test_seeds_v0_1_provenance_valid() -> None:
    errors = validate(Path("ontology/v0.1/seeds.yaml"))
    assert errors == [], "seeds.yaml provenance gate failed:\n  - " + "\n  - ".join(errors)


def test_seeds_rejects_missing_verified_by(tmp_path: Path) -> None:
    bad = tmp_path / "seeds.yaml"
    bad.write_text(
        "last_verified: 2026-07-09\n"
        "seeds:\n"
        "  - url: https://example.com/a\n"
        "    title: A\n"
        "    covers_slugs: ['*']\n"
        "    resource_type: book\n"
        "    http_status: 200\n"
        "    # verified_by deliberately missing\n",
        encoding="utf-8",
    )
    errs = validate(bad)
    assert any("verified_by missing" in e for e in errs)


def test_seeds_rejects_stale_last_verified(tmp_path: Path) -> None:
    bad = tmp_path / "seeds.yaml"
    bad.write_text(
        "last_verified: 2020-01-01\n"
        "seeds:\n"
        "  - url: https://example.com/a\n"
        "    title: A\n"
        "    covers_slugs: ['*']\n"
        "    resource_type: book\n"
        "    verified_by: amith\n"
        "    http_status: 200\n"
        "    last_verified: 2020-01-01\n",
        encoding="utf-8",
    )
    errs = validate(bad)
    assert any("older than the 365-day" in e for e in errs)


def test_seeds_rejects_duplicate_urls(tmp_path: Path) -> None:
    bad = tmp_path / "seeds.yaml"
    bad.write_text(
        "last_verified: 2026-07-09\n"
        "seeds:\n"
        "  - url: https://example.com/a\n"
        "    title: A\n"
        "    covers_slugs: ['*']\n"
        "    resource_type: book\n"
        "    verified_by: amith\n"
        "    http_status: 200\n"
        "  - url: https://example.com/a\n"
        "    title: A again\n"
        "    covers_slugs: ['*']\n"
        "    resource_type: book\n"
        "    verified_by: amith\n"
        "    http_status: 200\n",
        encoding="utf-8",
    )
    errs = validate(bad)
    assert any("duplicate url" in e for e in errs)
