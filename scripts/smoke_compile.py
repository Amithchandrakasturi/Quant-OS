"""Phase B2 smoke compile: run one real compile+eval against a live LLM.

This is a smoke test, not a regression gate. Regression lives under
scripts/run_regressions.py with explicit golden cases. This script:

  - Requires a live LLM provider (Ollama / OpenAI / Anthropic).
  - Runs against the eigenvalues-and-eigenvectors concept by default.
  - Compiles + evaluates + asserts the eval gate passes.
  - Writes the approved module to out/modules/<slug>.json (auto-approves).
  - Skips itself with a clean message when no LLM is available, so it can
    sit in CI without burning through API credits.

Exit codes:
    0  smoke compile passed the eval gate
    3  no live LLM provider available
    4  compile produced a module but the eval gate rejected it
    5  retriever returned zero live candidates
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from quant_os import llm
from quant_os.compiler import compile_module, resolved_resources, ghost_module_for_offline
from quant_os.eval import evaluate
from quant_os.ontology import load_concepts
from quant_os.retriever import retrieve_candidates


def _find_concept(slug: str, ontology_dir: Path):
    for c in load_concepts(ontology_dir):
        if c.slug == slug or slug in c.aliases:
            return c
    raise SystemExit(f"concept '{slug}' not in {ontology_dir}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-compile one concept against the live LLM.")
    parser.add_argument("slug", nargs="?", default="eigenvalues-and-eigenvectors")
    parser.add_argument("--ontology-dir", default="ontology/v0.1")
    parser.add_argument("--no-verify", action="store_true", help="skip URL HTTP probes")
    parser.add_argument("--out-dir", default="out/modules")
    args = parser.parse_args()

    ontology_dir = REPO_ROOT / args.ontology_dir
    concept = _find_concept(args.slug, ontology_dir)

    if not llm.is_available():
        print(f"[skip] no live LLM provider available (provider={llm.LLMConfig.from_env().provider})")
        print("       Set QUANTOS_LLM_PROVIDER + OLLAMA running, or OPENAI_API_KEY.")
        return 3

    print(f"[*] retrieving live candidates for {concept.slug} (verify={not args.no_verify})...")
    retrieval = retrieve_candidates(
        concept,
        use_seeds=False,
        seeds_path=ontology_dir / "seeds.yaml",
        verify=not args.no_verify,
    )
    n_live = len(retrieval.live)
    n_total = len(retrieval.candidates)
    print(f"    live: {n_live} / {n_total}")
    if not n_live:
        print("[fail] no live candidates; cannot compile (Constitution P10).")
        return 5

    print(f"[*] compiling via {llm.LLMConfig.from_env().provider}...")
    module = compile_module(concept, retrieval)
    if module is None:
        print("[fail] compiler returned None unexpectedly.")
        return 4

    result = evaluate(module, concept, retrieval)
    for line in result.summary():
        print("    " + line)

    if not result.ok:
        print("[FAIL] module did not pass the eval gate.")
        return 4

    out_dir = REPO_ROOT / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = module.model_dump(mode="json")
    payload["_resolved_resources"] = [r.model_dump(mode="json") for r in resolved_resources(module)]
    out_path = out_dir / f"{concept.slug}.json"
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"[ok] smoke compile passed. module -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
