from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a Quant OS ontology version.")
    parser.add_argument(
        "ontology_dir",
        nargs="?",
        default="ontology/v0.1",
        help="Path to an ontology version directory.",
    )
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parents[1]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))

    try:
        from quant_os.ontology import validate_ontology
    except ModuleNotFoundError as exc:
        print(f"Missing Python dependency: {exc.name}", file=sys.stderr)
        print("Run these commands from the repository root:", file=sys.stderr)
        print("  python -m venv .venv", file=sys.stderr)
        print("  .\\.venv\\Scripts\\python.exe -m pip install -r requirements.txt", file=sys.stderr)
        return 2

    ontology_dir = Path(args.ontology_dir)
    report = validate_ontology(ontology_dir)
    print("\n".join(report.lines()))
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
