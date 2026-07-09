"""Phase B4 regression runner.

Iterates `evaluation/golden/*.yaml`, compiles + evaluates the matching
concept using the offline ghost pipeline (so the regression suite runs in
CI with zero LLM cost - exactly the CI/CD-for-curriculum idea the design
discussion demanded), and compares the eval output against the required
properties in each golden file. Exits non-zero on any regression.

This is the deterministic heart of the Constitution: a code change that
produces a worse eval is caught at the gate, not shipped.

Exit codes:
    0  every golden passes
    1  at least one golden regressed
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from quant_os.compiler import ghost_module_for_offline
from quant_os.eval import evaluate
from quant_os.ontology import load_concepts
from quant_os.retriever import retrieve_candidates


def _load_golden(golden_dir: Path) -> list[dict]:
    files = sorted(golden_dir.glob("*.yaml"))
    cases = []
    for f in files:
        with f.open("r", encoding="utf-8") as h:
            cases.append(yaml.safe_load(h))
    return cases


def run_one(cas: dict, ontology_dir: Path) -> tuple[bool, list[str]]:
    slug = cas["slug"]
    required_props = cas.get("required_property_scores", {}) or {}
    required_min_total = cas.get("min_total_score", 0)
    required_static = bool(cas.get("required_static_checks", True))
    required_url_live = bool(cas.get("required_url_liveness", True))

    concepts = load_concepts(ontology_dir)
    concept = next((c for c in concepts if c.slug == slug), None)
    if concept is None:
        return False, [f"golden {slug!r}: concept not in ontology {ontology_dir}"]

    retrieval = retrieve_candidates(
        concept,
        use_seeds=True,
        seeds_path=ontology_dir / "seeds.yaml",
        verify=False,  # seeds are pre-verified, regression runs hot
    )
    if not retrieval.live:
        return False, [f"golden {slug!r}: zero live candidates in seeds"]

    module = ghost_module_for_offline(concept, retrieval)
    if module is None:
        return False, [f"golden {slug!r}: ghost module produced None"]

    result = evaluate(module, concept, retrieval)
    failures: list[str] = list(result.failures)

    if required_static and not result.static_checks_passed:
        failures.append(f"static_checks_passed=False but golden requires True")

    if result.total_score < required_min_total:
        failures.append(
            f"total_score {result.total_score:.1f} below required {required_min_total}"
        )

    for prop, required_min in required_props.items():
        actual = result.property_scores.get(prop, 0.0)
        if actual < required_min:
            failures.append(
                f"property {prop!r}={actual:.1f} below required {required_min}"
            )

    if required_url_live and not result.static_checks_passed:
        failures.append("required_url_liveness gate failed (static checks failed)")

    return (not failures), failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the regression golden suite.")
    parser.add_argument("--golden-dir", default="evaluation/golden")
    parser.add_argument("--ontology-dir", default="ontology/v0.1")
    args = parser.parse_args()

    golden_dir = REPO_ROOT / args.golden_dir
    ontology_dir = REPO_ROOT / args.ontology_dir

    cases = _load_golden(golden_dir)
    if not cases:
        print(f"[warn] no golden cases found in {golden_dir}")
        return 0

    print(f"[*] running {len(cases)} golden case(s)")
    overall = True
    for cas in cases:
        ok, failures = run_one(cas, ontology_dir)
        slug = cas["slug"]
        if ok:
            print(f"    [pass] {slug}")
        else:
            print(f"    [FAIL] {slug}")
            for f in failures:
                print(f"        - {f}")
            overall = False

    return 0 if overall else 1


if __name__ == "__main__":
    raise SystemExit(main())
