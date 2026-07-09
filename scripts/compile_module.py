"""CLI to compile and verify ONE curriculum module.

Examples:
  # Offline dry run using seeds.yaml, no LLM call
  python scripts/compile_module.py eigenvalues-and-eigenvectors --no-llm

  # Real run with a live LLM provider
  $env:QUANTOS_LLM_PROVIDER = "ollama"  (or "openai" / "anthropic")
  python scripts/compile_module.py eigenvalues-and-eigenvectors

  # Use Google CSE instead of seeds
  $env:GOOGLE_API_KEY = "..."; $env:GOOGLE_CSE_ID = "..."
  python scripts/compile_module.py eigenvalues-and-eigenvectors --google
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from uuid import UUID

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from quant_os.compiler import (
    compile_module,
    ghost_module_for_offline,
    resolved_resources,
    rejections,
)
from quant_os.eval import evaluate
from quant_os.ontology import load_concepts
from quant_os.retriever import retrieve_candidates


def _find_concept(slug: str, ontology_dir: Path):
    concepts = load_concepts(ontology_dir)
    for c in concepts:
        if c.slug == slug or slug in c.aliases:
            return c
    raise SystemExit(
        f"Concept slug {slug!r} not found in {ontology_dir}. "
        f"Available: {', '.join(c.slug for c in concepts)}"
    )


def _print_module(module, concept, result):
    print("-" * 72)
    print(f"CONCEPT:     {concept.display_name}  [{concept.slug}]")
    print(f"MODULE:      {module.title}")
    print(f"DIFFICULTY:  {module.difficulty.value}")
    print(f"HOURS:       {module.estimated_hours}")
    print("-" * 72)
    print("LEARNING OBJECTIVES:")
    for o in module.learning_objectives:
        print(f"  - {o}")
    print("DELIVERABLES:")
    for d in module.deliverables:
        print(f"  - {d}")
    print("ASSESSMENT:")
    for a in module.assessment:
        print(f"  - {a}")
    print("-" * 72)
    print("RESOURCES:")
    for r in resolved_resources(module):
        print(f"  [{r.resource_type}] {r.title}")
        print(f"    URL:   {r.url}")
        print(f"    HOURS: {r.estimated_hours}")
        print(f"    WHY:   {r.why_selected or '(not given)'}")
        print(f"    REJECT ALT: {r.why_not_alternatives or '(not given)'}")
        print()
    rej = rejections(module)
    if rej:
        print(f"REJECTED CANDIDATES ({len(rej)}):")
        for r in rej:
            print(f"  - {r}")
    print("-" * 72)
    for line in result.summary():
        print(line)
    print("-" * 72)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compile and verify ONE curriculum module."
    )
    parser.add_argument("slug", help="Concept slug to compile (e.g. eigenvalues-and-eigenvectors)")
    parser.add_argument(
        "--ontology-dir", default="ontology/v0.1",
        help="Ontology version directory (default: ontology/v0.1)",
    )
    parser.add_argument(
        "--google", action="store_true",
        help="Use Google Custom Search instead of seeds.yaml.",
    )
    parser.add_argument(
        "--no-llm", action="store_true",
        help="Skip the LLM call; build a deterministic ghost module from seeds.",
    )
    parser.add_argument(
        "--no-verify", action="store_true",
        help="Skip HTTP HEAD verification of URLs (faster, less strict).",
    )
    parser.add_argument(
        "--json-out", default=None,
        help="Write the approved module JSON to this path.",
    )
    parser.add_argument(
        "--yes", action="store_true",
        help="Skip the human approval prompt (auto-approve). CI use only.",
    )
    args = parser.parse_args()

    ontology_dir = REPO_ROOT / args.ontology_dir
    concept = _find_concept(args.slug, ontology_dir)

    print(f"[*] retrieving resources for '{concept.slug}'...")
    retrieval = retrieve_candidates(
        concept,
        use_seeds=not args.google,
        seeds_path=ontology_dir / "seeds.yaml",
        verify=not args.no_verify,
    )
    print(f"    live candidates: {len(retrieval.live)} / {len(retrieval.candidates)}")
    if retrieval.errors:
        for e in retrieval.errors:
            print(f"    retriever error: {e}")
    if not retrieval.live:
        print("[!] No live candidates. Constitution P10: refusing to fabricate.")
        return 2

    if args.no_llm:
        print("[*] building offline ghost module (no LLM)...")
        module = ghost_module_for_offline(concept, retrieval)
    else:
        print("[*] compiling module via LLM...")
        from quant_os import llm
        if not llm.is_available():
            print("[!] LLM provider not available. Falling back to offline ghost module.")
            print("    Set QUANTOS_LLM_PROVIDER / API keys, or run with --no-llm.")
            module = ghost_module_for_offline(concept, retrieval)
        else:
            module = compile_module(concept, retrieval)

    if module is None:
        print("[!] Compiler returned None. No module produced.")
        return 3

    print("[*] evaluating module against the Constitution...")
    result = evaluate(module, concept, retrieval)
    _print_module(module, concept, result)

    if not result.ok:
        print("[FAILED] Module did not pass the evaluation gate.")
        return 4

    if args.yes:
        print("[*] auto-approved (--yes).")
        approved = True
    else:
        try:
            answer = input("Approve this module? [y/N]: ").strip().lower()
        except EOFError:
            answer = "n"
        approved = answer in ("y", "yes")

    if not approved:
        print("[REJECTED] Human gate denied.")
        return 5

    if args.json_out:
        payload = module.model_dump(mode="json")
        payload["_resolved_resources"] = [
            r.model_dump(mode="json") for r in resolved_resources(module)
        ]
        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"[OK] Approved module written to {out_path}")
    else:
        print("[OK] Module approved. No --json-out path given; nothing written.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
