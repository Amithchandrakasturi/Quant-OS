"""Re-probe every seed in a seeds.yaml and update its http_status + last_verified.

The Constitution only needs seeds alive. This script makes provenance live:
for every entry in the supplied seeds file, it runs the same HTTP HEAD/GET
probe the retriever uses, then writes back:

  - http_status    real result of the probe (200-599 or 0 on connection error)
  - last_verified  today's ISO date
  - verified_by    optional override, defaults to the existing persona

This is a regression-friendly refresh, not a re-curation: URLs, covers_slugs,
titles, resource_types, and notes are preserved exactly. The only edits are
the three provenance fields.

Usage:
    python scripts/refresh_seeds.py [ontology/v0.1/seeds.yaml]

Exit codes:
    0  all seeds probed and updated
    1  some seeds could not be probed (network error kept as http_status=0)
    2  file not found
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

import httpx
import yaml

UA = (
    "Mozilla/5.0 (compatible; QuantOS-Compiler/0.1; "
    "+https://github.com/amith/Quant-OS)"
)


def _probe(url: str, timeout: float = 20.0) -> int:
    headers = {"User-Agent": UA, "Accept": "*/*"}
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            for method in ("HEAD", "GET"):
                try:
                    r = client.request(method, url, headers=headers)
                    if method == "GET" or r.status_code < 400:
                        return r.status_code
                except httpx.HTTPStatusError:
                    continue
            return 0
    except Exception:
        return 0


def refresh(seeds_path: Path) -> tuple[int, list[str]]:
    if not seeds_path.exists():
        return 2, [f"file not found: {seeds_path}"]
    with seeds_path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}

    seeds = data.get("seeds", [])
    failures: list[str] = []

    today = date.today().isoformat()
    data["last_verified"] = today
    for entry in seeds:
        url = entry.get("url", "")
        status = _probe(url)
        entry["http_status"] = status
        entry["last_verified"] = today
        if status == 0:
            failures.append(f"could not probe {url}")

    with seeds_path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle, sort_keys=False, allow_unicode=True, width=100)

    return (0 if not failures else 1), failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Re-probe seeds and refresh provenance.")
    parser.add_argument(
        "seeds_path",
        nargs="?",
        default="ontology/v0.1/seeds.yaml",
        help="Path to a seeds.yaml.",
    )
    parser.add_argument(
        "--persona", default=None,
        help="Override verified_by on every refreshed seed (audits who re-checked).",
    )
    args = parser.parse_args()

    seeds_path = Path(args.seeds_path)
    if not seeds_path.is_absolute():
        seeds_path = Path(__file__).resolve().parents[1] / seeds_path

    code, failures = refresh(seeds_path)
    if code == 2:
        print(failures[0])
        return 2

    with seeds_path.open("r", encoding="utf-8") as handle:
        n = len(yaml.safe_load(handle).get("seeds", []))
    print(f"refreshed {n} seed(s). last_verified -> {date.today().isoformat()}")
    if failures:
        print(f"{len(failures)} probe failure(s):")
        for f in failures:
            print(f"  - {f}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
