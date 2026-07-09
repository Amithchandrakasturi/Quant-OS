"""Phase B2 run-all-concepts: compile every concept in an ontology.

Iterates every ConceptNode in an ontology version, runs the full
pipeline (retrieve -> compile -> eval -> write), and prints a manifest
to out/manifest.json summarising per-concept status.

Default mode is OFFLINE (ghost modules + seeds) so it always works in
CI without LLM credentials. To run the live LLM pipeline end-to-end:

    QUANTOS_LLM_PROVIDER=ollama \
    python scripts/run_all_concepts.py --live

Each concept's approved module is written to out/modules/<slug>.json.
The manifest is the single source of truth about per-concept status
for any regression testing that comes later.

Exit codes:
    0  every concept reached a PASS verdict
    1  at least one concept FAILED the eval gate
    2  one or more concepts had zero live candidates
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from quant_os import llm
from quant_os.compiler import (
    compile_module as llm_compile_module,
    ghost_module_for_offline,
    resolved_resources,
)
from quant_os.eval import evaluate
from quant_os.ontology import load_concepts
from quant_os.provenance import build_provenance, write_provenance
from quant_os.retriever import retrieve_candidates

def main() -> int:
    parser = argparse.ArgumentParser(description="Compile every concept in an ontology.")
    parser.add_argument("--ontology-dir", default="ontology/v0.1")
    parser.add_argument("--live", action="store_true", help="use the live LLM (default: offline ghost)")
    parser.add_argument("--google", action="store_true", help="use Google CSE (default: seeds only)")
    parser.add_argument("--no-verify", action="store_true", help="skip URL HTTP probe")
    parser.add_argument("--out-dir", default="out/modules")
    parser.add_argument("--manifest", default="out/manifest.json")
    args = parser.parse_args()

    ontology_dir = REPO_ROOT / args.ontology_dir
    concepts = load_concepts(ontology_dir)
    print(f"[*] {len(concepts)} concepts in {ontology_dir}")

    out_dir = REPO_ROOT / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = REPO_ROOT / args.manifest
    manifest_path.parent.mkdir(parents=True, exist_ok=True)

    by_slug: dict[str, dict] = {}
    overall = {"pass": 0, "fail": 0, "no_candidates": 0, "errors": 0}

    use_live_llm = args.live and llm.is_available()
    if args.live and not use_live_llm:
        print("[warn] --live requested but LLM not available; falling back to ghost modules.")

    for concept in concepts:
        print(f"--- {concept.slug}")
        retrieval = retrieve_candidates(
            concept,
            use_seeds=not args.google,
            seeds_path=ontology_dir / "seeds.yaml",
            verify=not args.no_verify,
        )
        n_live = len(retrieval.live)
        if n_live == 0:
            print(f"    [no_candidates] {n_live} live candidates")
            by_slug[concept.slug] = {"status": "no_candidates", "live": 0, "total": 0}
            overall["no_candidates"] += 1
            continue

        if use_live_llm:
            module = llm_compile_module(concept, retrieval)
        else:
            module = ghost_module_for_offline(concept, retrieval)
        if module is None:
            print(f"    [error] compiler returned None")
            by_slug[concept.slug] = {"status": "error", "live": n_live, "total": len(retrieval.candidates)}
            overall["errors"] += 1
            continue

        result = evaluate(module, concept, retrieval)
        if result.ok:
            payload = module.model_dump(mode="json")
            payload["_resolved_resources"] = [r.model_dump(mode="json") for r in resolved_resources(module)]
            (out_dir / f"{concept.slug}.json").write_text(
                json.dumps(payload, indent=2), encoding="utf-8")

            llm_cfg = llm.LLMConfig.from_env() if use_live_llm else None
            prov = build_provenance(
                module=module,
                concept=concept,
                retrieval=retrieval,
                llm_provider=llm_cfg.provider if llm_cfg else "offline-ghost",
                llm_model=llm_cfg.model if llm_cfg else None,
                eval_score=result.total_score,
                eval_static_passed=result.static_checks_passed,
            )
            prov_path = write_provenance(prov)
            print(f"    [pass] score={result.total_score:.1f} provenance={prov_path.name}")
            by_slug[concept.slug] = {
                "status": "pass",
                "score": result.total_score,
                "live": n_live,
                "total": len(retrieval.candidates),
                "provenance": str(prov_path.relative_to(REPO_ROOT)) if prov_path.is_absolute() else str(prov_path),
            }
            overall["pass"] += 1
        else:
            print(f"    [fail] score={result.total_score:.1f} failures={len(result.failures)}")
            by_slug[concept.slug] = {
                "status": "fail",
                "score": result.total_score,
                "failures": result.failures,
                "live": n_live,
                "total": len(retrieval.candidates),
            }
            overall["fail"] += 1

    manifest = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "ontology_dir": str(ontology_dir.relative_to(REPO_ROOT)),
        "llm_mode": "live" if use_live_llm else "offline-ghost",
        "llm_run_id": llm.current_run_id() if use_live_llm else None,
        "retrieval_mode": "google" if args.google else "seeds",
        "verify_urls": not args.no_verify,
        "overall": overall,
        "concepts": by_slug,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("\n" + "="*60)
    print(f"PASS={overall['pass']}  FAIL={overall['fail']}  "
          f"NO_CANDIDATES={overall['no_candidates']}  ERRORS={overall['errors']}")
    print(f"manifest -> {manifest_path}")
    if overall["fail"] or overall["errors"]:
        return 1
    if overall["no_candidates"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
