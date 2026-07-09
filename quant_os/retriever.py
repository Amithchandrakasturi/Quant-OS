"""Resource retriever for Quant OS.

Deterministic first, tool-backed always. The retriever NEVER lets an LLM
invent URLs. It either:
  - calls Google Custom Search API, or
  - reads hand-verified URLs from seeds.yaml

Both paths then run a real HTTP HEAD/GET against each URL to confirm the
resource is alive. Dead links are filtered out and reported.

Public API:
  retrieve_candidates(concept: ConceptNode, *, use_seeds: bool, seeds_path)
    -> RetrievalResult
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import yaml

from quant_os.schema import ConceptNode


@dataclass(frozen=True)
class Candidate:
    url: str
    title: str
    snippet: str = ""
    source: str = ""              # "google" | "seeds" | "test"
    resource_type: str | None = None
    http_status: int | None = None
    final_url: str | None = None
    dead: bool = True

    def as_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "title": self.title,
            "snippet": self.snippet,
            "source": self.source,
            "resource_type": self.resource_type,
            "http_status": self.http_status,
            "final_url": self.final_url,
            "dead": self.dead,
        }


@dataclass
class RetrievalResult:
    concept_slug: str
    candidates: list[Candidate] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def live(self) -> list[Candidate]:
        return [c for c in self.candidates if not c.dead]

    @property
    def ok(self) -> bool:
        return bool(self.live) and not self.errors


# ---------------------------------------------------------------------------
# Query construction
# ---------------------------------------------------------------------------

def build_queries(concept: ConceptNode) -> list[str]:
    """Build several diverse search queries from a ConceptNode."""
    name = concept.display_name
    tokens = [
        name,
        "lecture notes",
        name,
        "course syllabus",
        name,
        "textbook",
        name,
        "tutorial implementation python",
        name,
        "applied finance",
    ]
    queries: list[str] = []
    for i in range(0, len(tokens) - 1, 2):
        queries.append(f"{tokens[i]} {tokens[i + 1]}")
    # Add alias-based queries if present
    for alias in concept.aliases[:2]:
        queries.append(f"{alias} lecture notes")
    return queries


# ---------------------------------------------------------------------------
# Google Custom Search
# ---------------------------------------------------------------------------

GOOGLE_CSE_ENDPOINT = "https://www.googleapis.com/customsearch/v1"


def _google_search(
    query: str,
    api_key: str,
    cse_id: str,
    num: int = 10,
) -> list[Candidate]:
    params = {"key": api_key, "cx": cse_id, "q": query, "num": num}
    with httpx.Client(timeout=30.0) as client:
        resp = client.get(GOOGLE_CSE_ENDPOINT, params=params)
        resp.raise_for_status()
        data = resp.json()
    out: list[Candidate] = []
    for item in data.get("items", []):
        out.append(
            Candidate(
                url=item.get("link", ""),
                title=item.get("title", ""),
                snippet=item.get("snippet", ""),
                source="google",
            )
        )
    return out


# ---------------------------------------------------------------------------
# Seeds fallback
# ---------------------------------------------------------------------------

def _load_seeds(seeds_path: Path) -> list[dict[str, Any]]:
    if not seeds_path.exists():
        return []
    with seeds_path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    return data.get("seeds", [])


def _seeds_for_concept(
    concept: ConceptNode, all_seeds: list[dict[str, Any]]
) -> list[Candidate]:
    """Return seed entries whose `covers_slugs` intersects the concept."""
    slug = concept.slug
    out: list[Candidate] = []
    for entry in all_seeds:
        covers = entry.get("covers_slugs", [])
        if slug in covers or "*" in covers:
            out.append(
                Candidate(
                    url=entry["url"],
                    title=entry.get("title", entry["url"]),
                    snippet=entry.get("notes", ""),
                    source="seeds",
                    resource_type=entry.get("resource_type"),
                )
            )
    return out


# ---------------------------------------------------------------------------
# Link verification
# ---------------------------------------------------------------------------

_USER_AGENT = (
    "Mozilla/5.0 (compatible; QuantOS-Compiler/0.1; "
    "+https://github.com/amith/Quant-OS)"
)


def _verify_url(url: str, timeout: float = 15.0) -> tuple[int | None, str | None, bool]:
    """Return (status, final_url, is_alive). HEAD first, fall back to GET."""
    headers = {"User-Agent": _USER_AGENT, "Accept": "*/*"}
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            for method in ("HEAD", "GET"):
                try:
                    r = client.request(method, url, headers=headers)
                    if method == "GET" or r.status_code < 400:
                        return r.status_code, str(r.url), 200 <= r.status_code < 400
                except httpx.UnsupportedProtocol:
                    return None, None, False
                except httpx.HTTPStatusError:
                    continue
        return None, None, False
    except Exception:
        return None, None, False


def _verify_candidates(candidates: list[Candidate]) -> list[Candidate]:
    verified: list[Candidate] = []
    for c in candidates:
        if not c.url:
            verified.append(Candidate(**{**c.as_dict(), "dead": True}))
            continue
        status, final_url, alive = _verify_url(c.url)
        verified.append(
            Candidate(
                url=c.url,
                title=c.title,
                snippet=c.snippet,
                source=c.source,
                resource_type=c.resource_type,
                http_status=status,
                final_url=final_url,
                dead=not alive,
            )
        )
    return verified


# ---------------------------------------------------------------------------
# Public entrypoint
# ---------------------------------------------------------------------------

def retrieve_candidates(
    concept: ConceptNode,
    *,
    use_seeds: bool = False,
    seeds_path: Path | None = None,
    verify: bool = True,
    max_per_query: int = 10,
) -> RetrievalResult:
    """Run retrieval for one concept.

    - If `use_seeds` is True, only the seeds.yaml file is used (offline mode).
    - Otherwise, Google Custom Search is attempted; if API keys are missing,
      we fall back to seeds automatically so the pipeline is never blocked.
    - `verify=True` (default) runs real HTTP HEAD/GET against every URL.
      Set `verify=False` in unit tests to skip network I/O.
    """
    if seeds_path is None:
        seeds_path = Path("ontology/v0.1/seeds.yaml")

    result = RetrievalResult(concept_slug=concept.slug)
    raw_candidates: list[Candidate] = []

    if use_seeds:
        raw_candidates = _seeds_for_concept(concept, _load_seeds(seeds_path))
        if not raw_candidates:
            result.errors.append(
                f"seeds mode requested but seeds.yaml has no entries for "
                f"concept slug '{concept.slug}'"
            )
    else:
        api_key = os.getenv("GOOGLE_API_KEY", "").strip()
        cse_id = os.getenv("GOOGLE_CSE_ID", "").strip()
        if api_key and cse_id:
            seen: set[str] = set()
            for q in build_queries(concept):
                try:
                    found = _google_search(q, api_key, cse_id, num=max_per_query)
                except Exception as exc:
                    result.errors.append(
                        f"google search failed for query {q!r}: {exc}"
                    )
                    continue
                for c in found:
                    if c.url and c.url not in seen:
                        seen.add(c.url)
                        raw_candidates.append(c)
        else:
            # Auto-fallback to seeds so the pipeline keeps working.
            raw_candidates = _seeds_for_concept(concept, _load_seeds(seeds_path))
            if not raw_candidates:
                result.errors.append(
                    "Google CSE credentials not set (GOOGLE_API_KEY, "
                    "GOOGLE_CSE_ID) and no seed URL covers this concept."
                )

    if verify and raw_candidates:
        result.candidates = _verify_candidates(raw_candidates)
    else:
        result.candidates = [
            Candidate(**{**c.as_dict(), "dead": False}) for c in raw_candidates
        ]

    return result
