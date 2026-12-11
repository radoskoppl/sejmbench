#!/usr/bin/env python3
"""Fixture manifest + balance report builder for the claim-verification lane
(claimverify/0.1, issue #3 phase 1, commit C).

Contract: CODEBOOK section 15 (frozen in commit A BEFORE any fixture byte)
and docs/claim-verification-design.md sections 2, 5, 8. Commit C ships:

  fixtures/claimverify/manifest.json  header + claims (each with the sha256
                                      ``input_digest`` of its lane-input
                                      block, design section 2)
  fixtures/claimverify/balance.json   per-(template, perturbation, verdict)
                                      counts, per-source ``not_decidable``
                                      split, applicable-but-empty cells and
                                      the section 5 expectation checks, on
                                      BOTH the full GT stream and the
                                      manifest subset

Design decisions recorded here BEFORE the implementation (house rule):

1. Manifest row subset = deterministic even stride over the full GT stream
   (default 300 rows). ``CROSS_DIV`` pairs within the subset (the generator
   sees the subset list); the stride covers every term, and the exact
   selection is reproduced from ``generation_params`` in the header -- the
   manifest never depends on ambient state.

2. Generator/builder identity is pinned CONTENT-wise (``generator_sha256`` /
   ``builder_sha256``), not by commit sha: a commit sha in the header would be
   circular for the landing commit and would drift under ``--check``. The
   sha256 pin chain of design section 2 (GT stream + module hashes) is the
   provenance mechanism for this lane; ``verify_provenance.py`` is NOT run
   here (judge P3-6 disposition, design section 2).

3. ``--check`` regenerates BOTH artifacts with the default parameters and
   requires byte-identity with the committed files. A manifest built with
   non-default parameters fails ``--check`` by construction (the canonical
   invocation is the only publishable one) -- drift is loud, never silent.

4. The full-stream balance tally walks every (row, template, perturbation)
   cell of the GT stream via the commit-B generator core and stores only
   counters, so the balance report is about the whole population, not just
   the manifest subset (design section 5: the balance report states the
   observed distribution). The frozen section 15.6(2) cell minimum is
   ENFORCED on the committed manifest by ``check()`` via
   ``cell_minimum_violations`` (every applicable cell >= 20 claims); the
   section 8 / 11 allocation-table discipline additionally applies to the
   phase-2 selection set at selection time, where shortfalls must be
   explicitly reasoned.

No model runs, no network: everything derives from the pinned GT stream by
committed code (design section 2 validity argument).
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import claim_verify as cv  # noqa: E402

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GT_PATH = os.path.join(REPO_ROOT, "docs", "population", "gt-full.jsonl.gz")
POPULATION_META = os.path.join(
    REPO_ROOT, "docs", "population", "population-v0.5.json")
OUT_DIR = os.path.join(REPO_ROOT, "fixtures", "claimverify")
MANIFEST_PATH = os.path.join(OUT_DIR, "manifest.json")
BALANCE_PATH = os.path.join(OUT_DIR, "balance.json")

DEFAULT_ROWS = 300

LANE = "claimverify"
SCHEMA_VERSION = "0.1"


# ---------------------------------------------------------------------------
# Canonicalization helpers (design section 2: input_digest pins exact bytes)
# ---------------------------------------------------------------------------

def canonical_json(obj: Any) -> str:
    """Canonical JSON: sorted keys, compact separators, UTF-8, no spaces.

    The same convention as every pinned digest in this repo; the lane-input
    digest is sha256 of these bytes, so the exact model-visible artifact is
    pinned per claim, not reconstructed (design section 2).
    """
    return json.dumps(obj, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"))


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Lane input (design section 7, track A): GT-aggregate block, never raw votes
# ---------------------------------------------------------------------------

def lane_aggregate(row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The per-division GT-aggregate block exactly as it stands in the GT row.

    Headline counters, the seed-rule block and the per-track tally table --
    the same artifact the verdict functions consume (judge P1-1 coherence):
    the lane input is derived from the same row by the same committed data,
    so ``not_decidable`` is genuinely under-determined from the input.
    """
    if row is None:
        return None
    metric = row["metric"]
    return {
        "margin_all": metric["margin_all"],
        "n_active": metric["n_active"],
        "seed_rule": metric["seed_rule"],
        "tracks": metric["tracks"],
    }


def lane_input(nl: str, aggregate: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The full track-A lane input: claim text + aggregate block.

    A ``None`` aggregate is the BAD_REF empty-aggregate form (design
    section 7): the explicit out-of-universe marker travels WITH the input,
    the model never has to guess that the reference is absent.
    """
    if aggregate is None:
        return {
            "claim_text": nl,
            "aggregate": None,
            "bad_ref": True,
        }
    return {
        "claim_text": nl,
        "aggregate": aggregate,
        "bad_ref": False,
    }


# ---------------------------------------------------------------------------
# Full-stream balance tally (counters only -- no claim bodies retained)
# ---------------------------------------------------------------------------

def _blank_cells() -> Dict[str, Dict[str, Dict[str, int]]]:
    return {t: {p: {} for p in cv.PERTURBATIONS} for t in cv.TEMPLATES}


def _tally(cells: Dict[str, Dict[str, Dict[str, int]]], template: str,
           perturbation: str, key: str) -> None:
    per = cells[template][perturbation]
    per[key] = per.get(key, 0) + 1


def stream_balance(rows: List[Dict[str, Any]],
                   seed: int) -> Dict[str, Any]:
    """Walk every applicable (row, template, perturbation) cell; count
    verdicts, not_decidable sources and empty-cell reasons; verify the
    section 5 FLIP-inversion expectation on every (NONE, FLIP) row pair."""
    cells = _blank_cells()
    nd_sources: Dict[str, int] = {}
    flip_verdict: Dict[Tuple[str, int], str] = {}
    none_verdict: Dict[Tuple[str, int], str] = {}
    pairs = 0
    violations = 0

    for index, row in enumerate(rows):
        for template in cv.TEMPLATES:
            for perturbation in cv.PERTURBATIONS:
                if not cv.APPLICABILITY[template][perturbation]:
                    continue
                claim, reason = cv._build_claim(rows, index, template,
                                                perturbation, seed)
                if claim is None:
                    _tally(cells, template, perturbation,
                           "empty:%s" % reason)
                    continue
                _tally(cells, template, perturbation, claim["verdict"])
                if claim["nd_source"] is not None:
                    nd_sources[claim["nd_source"]] = (
                        nd_sources.get(claim["nd_source"], 0) + 1)
                key = (template, index)
                if perturbation == "NONE":
                    none_verdict[key] = claim["verdict"]
                elif perturbation == "FLIP":
                    flip_verdict[key] = claim["verdict"]

    # Section 5 expectation: FLIP inverts supported -> refuted (the mirrored
    # refuted -> supported direction holds on non-tie rows only and is NOT
    # checked as a universal; the docstring of _flip_outcome records why).
    for key, base in none_verdict.items():
        flipped = flip_verdict.get(key)
        if flipped is None:
            continue  # base cell empty (e.g. ABSDIFF flip_no_contrast)
        if base == cv.SUPPORTED:
            pairs += 1
            if flipped != cv.REFUTED:
                violations += 1

    return {
        "rows": len(rows),
        "verdicts": cells,
        "nd_sources": {k: nd_sources[k] for k in sorted(nd_sources)},
        "flip_inversion": {"pairs": pairs, "violations": violations,
                           "holds": violations == 0 and pairs > 0},
    }


# ---------------------------------------------------------------------------
# Manifest assembly
# ---------------------------------------------------------------------------

def select_rows(rows: List[Dict[str, Any]], n_rows: int) -> List[Dict[str, Any]]:
    """Deterministic even stride over the full stream (decision 1)."""
    if n_rows <= 0 or n_rows >= len(rows):
        return list(rows)
    step = max(1, len(rows) // n_rows)
    return rows[::step][:n_rows]


def build_manifest_claims(rows: List[Dict[str, Any]],
                          seed: int) -> List[Dict[str, Any]]:
    claims, _skipped = cv.generate(rows, seed=seed)
    out: List[Dict[str, Any]] = []
    for claim in claims:
        aggregate = lane_aggregate(
            None if claim["verdict"] == cv.NOT_DECIDABLE
            and claim["nd_source"] == "bad_ref"
            else _row_by_id.get(claim["form"]["div"]))
        block = lane_input(claim["nl"], aggregate)
        out.append({
            "claim_id": claim["claim_id"],
            "template": claim["template"],
            "perturbation": claim["perturbation"],
            "form": claim["form"],
            "nl": claim["nl"],
            "verdict": claim["verdict"],
            "nd_source": claim["nd_source"],
            "lane_input": block,
            "input_digest": sha256_hex(canonical_json(block)),
        })
    return out


_row_by_id: Dict[str, Dict[str, Any]] = {}


def load_gt_rows() -> List[Dict[str, Any]]:
    with gzip.open(GT_PATH, "rt", encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh]
    _row_by_id.update((r["id"], r) for r in rows)
    return rows


def build_all(seed: int = cv.DEFAULT_SEED,
              n_rows: int = DEFAULT_ROWS) -> Tuple[Dict[str, Any],
                                                   Dict[str, Any], List[Dict[str, Any]]]:
    rows = load_gt_rows()
    with open(POPULATION_META, "r", encoding="utf-8") as fh:
        population_schema = json.load(fh)["schema"]

    header = {
        "lane": LANE,
        "schema_version": SCHEMA_VERSION,
        "generated_by": "scripts/claim_build.py",
        "builder_sha256": file_sha256(os.path.abspath(__file__)),
        "generator": "scripts/claim_verify.py",
        "generator_sha256": file_sha256(
            os.path.join(REPO_ROOT, "scripts", "claim_verify.py")),
        "generator_commit_note": (
            "generator/builder identity is pinned content-wise via the "
            "sha256 fields above; a commit sha here would be circular for "
            "the landing commit and drift under --check"),
        "generation_params": {"seed": seed, "manifest_rows": n_rows},
        "gt_stream": os.path.relpath(GT_PATH, REPO_ROOT),
        "gt_stream_sha256": file_sha256(GT_PATH),
        "population_bookkeeping_schema": population_schema,
        "verify_provenance": (
            "verify_provenance.py is NOT run for this lane (design section 2,"
            " judge P3-6); the sha256 pin chain in this header is the "
            "provenance mechanism"),
        "claim_count": 0,
    }

    subset = select_rows(rows, n_rows)
    claims = build_manifest_claims(subset, seed)
    header["claim_count"] = len(claims)

    balance = {
        "lane": LANE,
        "schema_version": SCHEMA_VERSION,
        "full_stream": stream_balance(rows, seed),
        "manifest": manifest_balance(claims),
    }
    return header, balance, claims


def manifest_balance(claims: List[Dict[str, Any]]) -> Dict[str, Any]:
    cells = _blank_cells()
    nd_sources: Dict[str, int] = {}
    for claim in claims:
        _tally(cells, claim["template"], claim["perturbation"],
               claim["verdict"])
        if claim["nd_source"] is not None:
            nd_sources[claim["nd_source"]] = (
                nd_sources.get(claim["nd_source"], 0) + 1)
    return {
        "claims": len(claims),
        "verdicts": cells,
        "nd_sources": {k: nd_sources[k] for k in sorted(nd_sources)},
    }


#: CODEBOOK section 15.6 item 2 (frozen): every applicable (template,
#: perturbation) cell carries at least this many claims in the published
#: manifest, or the shortfall is explicitly reasoned. ``check()`` enforces
#: the threshold on the committed manifest; the phase-2 selection set is
#: additionally subject to the section 11 allocation discipline at
#: selection time.
CELL_MINIMUM = 20


def cell_minimum_violations(claims: List[Dict[str, Any]]) -> List[str]:
    """Applicable cells below the frozen 15.6(2) minimum, sorted (t, p)."""
    counts: Dict[str, Dict[str, int]] = {}
    for claim in claims:
        counts.setdefault(claim["template"], {}).setdefault(
            claim["perturbation"], 0)
        counts[claim["template"]][claim["perturbation"]] += 1
    bad: List[str] = []
    for template, per_p in cv.APPLICABILITY.items():
        for perturbation, applicable in per_p.items():
            if not applicable:
                continue
            n = counts.get(template, {}).get(perturbation, 0)
            if n < CELL_MINIMUM:
                bad.append("%s/%s=%d" % (template, perturbation, n))
    return sorted(bad)


# ---------------------------------------------------------------------------
# Serialization + --check
# ---------------------------------------------------------------------------

def dumps_manifest(header: Dict[str, Any],
                   claims: List[Dict[str, Any]]) -> str:
    return json.dumps({"header": header, "claims": claims}, indent=1) + "\n"


def dumps_balance(balance: Dict[str, Any]) -> str:
    return json.dumps(balance, indent=1) + "\n"


def _write(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def build_and_write() -> int:
    header, balance, claims = build_all()
    os.makedirs(OUT_DIR, exist_ok=True)
    _write(MANIFEST_PATH, dumps_manifest(header, claims))
    _write(BALANCE_PATH, dumps_balance(balance))
    fs = balance["full_stream"]
    print("claim-build: claims=%d (from %d-row stride of %d GT rows)"
          % (len(claims), header["generation_params"]["manifest_rows"],
             fs["rows"]))
    print("claim-build: full-stream flip-inversion pairs=%d violations=%d "
          "holds=%s" % (fs["flip_inversion"]["pairs"],
                        fs["flip_inversion"]["violations"],
                        fs["flip_inversion"]["holds"]))
    print("claim-build: full-stream nd sources=%s" % (fs["nd_sources"],))
    return 0


def check() -> int:
    """Regenerate with defaults; require byte-identity (decision 3) and the
    frozen 15.6(2) per-cell minimum on the regenerated manifest."""
    header, balance, claims = build_all()
    problems = []
    for path, text in ((MANIFEST_PATH, dumps_manifest(header, claims)),
                       (BALANCE_PATH, dumps_balance(balance))):
        if not os.path.exists(path):
            problems.append("%s missing (run: python scripts/claim_build.py)"
                            % os.path.relpath(path, REPO_ROOT))
            continue
        with open(path, "r", encoding="utf-8") as fh:
            current = fh.read()
        if current != text:
            problems.append(
                "%s drifted from the deterministic regeneration "
                "(regenerate in-place: python scripts/claim_build.py)"
                % os.path.relpath(path, REPO_ROOT))
    for violation in cell_minimum_violations(claims):
        problems.append("section 15.6(2) cell minimum %d violated: %s"
                        % (CELL_MINIMUM, violation))
    for problem in problems:
        print("claim-build CHECK FAILED: %s" % problem)
    print("claim-build: check %s" % ("OK" if not problems else "FAILED"))
    return 1 if problems else 0


def main(argv: List[str]) -> int:
    mode = "build"
    for arg in argv[1:]:
        if arg == "--check":
            mode = "check"
        elif arg in ("build", "--build"):
            mode = "build"
        else:
            print("usage: claim_build.py [--check]  (default: build)",
                  file=sys.stderr)
            return 2
    return check() if mode == "check" else build_and_write()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
