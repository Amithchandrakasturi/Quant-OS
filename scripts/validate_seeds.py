"""Validate ontology/v0.X/seeds.yaml provenance fields.

The Constitution only asks that seeds exist and are alive; this script
enforces the auditability rules added in Phase A2:

  - `last_verified` is an ISO 8601 date and <= 365 days old.
  - `verified_by` is a non-empty string.
  - `http_status` is an integer in [200, 599] OR recorded missing.
  - `covers_slugs` is non-empty.
  - No duplicate URLs.

Does NOT perform live HTTP probes. The retriever is responsible for that.
This is the deterministic gate that catches hand-editing mistakes before
a compile run, feeding failures back as a non-zero exit code.
"""

from __future__ import annotations

import sys
from datetime import date, datetime
from pathlib import Path

import yaml


def _parse_iso(d) -> date | None:
    if d is None:
        return None
    if isinstance(d, date):
        return d
    try:
        return datetime.strptime(str(d), "%Y-%m-%d").date()
    except ValueError:
        return None


def validate(seeds_path: Path) -> list[str]:
    if not seeds_path.exists():
        return [f"seeds file not found: {seeds_path}"]

    with seeds_path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}

    errors: list[str] = []
    seeds = data.get("seeds", [])
    if not isinstance(seeds, list):
        return [f"{seeds_path}: `seeds` must be a list"]
    if not seeds:
        return [f"{seeds_path}: no seed entries"]

    file_last_verified = _parse_iso(data.get("last_verified"))
    if file_last_verified is None:
        errors.append(f"{seeds_path}: top-level `last_verified` missing or not ISO date")

    seen_urls: dict[str, int] = {}
    for i, entry in enumerate(seeds, 1):
        url = entry.get("url", "")
        if not url:
            errors.append(f"seed #{i}: missing url")
            continue
        if url in seen_urls:
            errors.append(f"seed #{i}: duplicate url {url} (also entry {seen_urls[url]})")
        seen_urls[url] = i

        if not entry.get("covers_slugs"):
            errors.append(f"seed {url}: covers_slugs missing or empty")

        if entry.get("verified_by") in (None, ""):
            errors.append(f"seed {url}: verified_by missing (Phase A2 provenance rule)")

        status = entry.get("http_status")
        if status is None:
            errors.append(f"seed {url}: http_status missing (Phase A2 provenance rule)")
        elif not isinstance(status, int) or status < 200 or status > 599:
            errors.append(f"seed {url}: http_status {status!r} out of [200, 599]")

        lv = _parse_iso(entry.get("last_verified") or data.get("last_verified"))
        if lv is None:
            errors.append(f"seed {url}: last_verified not an ISO date")
        else:
            age = (date.today() - lv).days
            if age > 365:
                errors.append(
                    f"seed {url}: last_verified {lv} is {age} days old, older "
                    f"than the 365-day freshness gate"
                )

    return errors


def main() -> int:
    seeds_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("ontology/v0.1/seeds.yaml")
    if not seeds_path.is_absolute():
        seeds_path = Path(__file__).resolve().parents[1] / seeds_path
    errs = validate(seeds_path)
    if errs:
        print(f"seeds validation: FAIL ({len(errs)} error(s))")
        for e in errs:
            print(f"  - {e}")
        return 1
    print(f"seeds validation: PASS ({len(yaml.safe_load(seeds_path.read_text(encoding='utf-8'))['seeds'])} entries)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
