#!/usr/bin/env python3
"""Tier-1 vector canonicalizer (issue #26): Lean exporter output -> tier1.json.

The Lean exporter (`docs/lean/ExportVectors.lean`) computes every vector's
`expected` block directly from the machine-checked `Sejmbench.SeedRule`
definitions and prints `<vector_id>\t<compact expected JSON>` per vector.
This script is the canonicalizer: it rebuilds `docs/lean/test-vectors/
tier1.json` from the committed manifest (descriptions, inputs, key order and
provenance fields are preserved verbatim) with the Lean-computed expected
blocks spliced in, recomputes every vector's integrity sha256 (canonical
`{"input","expected"}`, sort_keys, ensure_ascii=False, compact separators)
and pins `codebook_sha256` (sha256 of the committed `CODEBOOK.md`, the
normative source of the codebook_version field).

Modes:
  --from-lean FILE   rebuild the manifest from the Lean exporter output FILE
  --run-lean         instead of --from-lean, run the Lean exporter ourselves
                     (`lake env lean --run ExportVectors.lean test-vectors/tier1.json`
                     in docs/lean; lake must be on PATH)
  --out FILE         write the regenerated manifest to FILE (default: stdout
                     unless --in-place)
  --in-place         overwrite the committed tier1.json with the regenerated one
  --check            after regenerating, byte-compare with the committed
                     tier1.json and exit 1 on drift (CI gate: regenerate +
                     byte-identity; the diff of a legit change must be reviewed)

Determinism: the output is a pure function of the Lean exporter output plus
the committed manifest's non-expected fields. `lean_commit` and
`seed_rule_sha256` are carried over from the committed manifest (the exporter
derives expected values from the working-tree SeedRule.lean, which must still
hash to the pinned seed_rule_sha256 — drift is a loud error, telling the
maintainer to refresh provenance explicitly).
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
VECTORS_PATH = os.path.join(ROOT, "docs", "lean", "test-vectors", "tier1.json")
SEEDRULE_PATH = os.path.join(ROOT, "docs", "lean", "Sejmbench", "SeedRule.lean")
CODEBOOK_PATH = os.path.join(ROOT, "CODEBOOK.md")
LEAN_EXPORTER = os.path.join(ROOT, "docs", "lean", "ExportVectors.lean")

EXPECTED_KEYS = ["winner", "tie", "method", "margin", "n_active",
                 "seedYes", "seedNo", "seedAbstain",
                 "track_membership", "decisive_winner"]
INT_FIELDS = ("margin", "n_active", "seedYes", "seedNo", "seedAbstain")


def sha256_file(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def load_committed():
    with open(VECTORS_PATH, encoding="utf-8") as fh:
        return json.load(fh, object_pairs_hook=dict)


def parse_lean_output(path):
    """Parse `<vector_id>\t<expected JSON>` lines into a dict keyed by id,
    with strict type validation (bool/int are not interchangeable)."""
    out = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if not line.strip():
                continue
            if "\t" not in line:
                raise SystemExit(f"lean output line has no tab separator: {line!r}")
            vid, payload = line.split("\t", 1)
            exp = json.loads(payload, object_pairs_hook=dict)
            if list(exp.keys()) != EXPECTED_KEYS:
                raise SystemExit(f"{vid}: unexpected expected key order {list(exp.keys())}")
            if type(exp["tie"]) is not bool:
                raise SystemExit(f"{vid}: tie must be a bool, got {exp['tie']!r}")
            for k in INT_FIELDS:
                if type(exp[k]) is not int:
                    raise SystemExit(f"{vid}: {k} must be an int, got {exp[k]!r}")
            for k in ("winner", "method"):
                if type(exp[k]) is not str:
                    raise SystemExit(f"{vid}: {k} must be a string, got {exp[k]!r}")
            dw = exp["decisive_winner"]
            if dw is not None and type(dw) is not str:
                raise SystemExit(f"{vid}: decisive_winner must be a string or null, got {dw!r}")
            if dw is None and not exp["tie"]:
                raise SystemExit(f"{vid}: decisive_winner null but tie is false")
            if dw is not None and exp["tie"]:
                raise SystemExit(f"{vid}: decisive_winner set but tie is true")
            if dw is not None and dw != exp["winner"]:
                raise SystemExit(f"{vid}: decisive_winner {dw!r} != winner {exp['winner']!r}")
            tm = exp["track_membership"]
            if not isinstance(tm, dict) or not tm or \
                    not all(type(b) is bool for b in tm.values()):
                raise SystemExit(f"{vid}: track_membership must be a non-empty bool map")
            out[vid] = exp
    return out


def canonical_vector_sha(v):
    canon = json.dumps({"input": v["input"], "expected": v["expected"]},
                       sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def rebuild(lean_expected):
    committed = load_committed()
    committed_ids = {v["vector_id"] for v in committed["vectors"]}
    if set(lean_expected) != committed_ids:
        raise SystemExit(f"vector id mismatch: lean={sorted(lean_expected)} committed={sorted(committed_ids)}")
    if committed.get("seed_rule_sha256") != sha256_file(SEEDRULE_PATH):
        raise SystemExit("working-tree SeedRule.lean drifted from the manifest's "
                         "seed_rule_sha256; refresh provenance explicitly before regenerating")

    vectors = []
    for v in committed["vectors"]:
        exp = lean_expected[v["vector_id"]]
        rebuilt = {}
        for key in v.keys():
            if key == "expected":
                rebuilt["expected"] = {k: exp[k] for k in EXPECTED_KEYS}
            else:
                rebuilt[key] = v[key]
        rebuilt["sha256"] = canonical_vector_sha(rebuilt)
        vectors.append(rebuilt)

    data = {}
    for key in committed.keys():
        if key == "vectors":
            data["vectors"] = vectors
        else:
            data[key] = committed[key]
    data["codebook_sha256"] = sha256_file(CODEBOOK_PATH)
    return data


def render(data):
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def main():
    ap = argparse.ArgumentParser(description="Tier-1 vector canonicalizer: Lean exporter output -> tier1.json")
    ap.add_argument("--from-lean", metavar="FILE", help="Lean exporter output (TSV lines)")
    ap.add_argument("--run-lean", action="store_true",
                    help="run the Lean exporter via lake instead of --from-lean")
    ap.add_argument("--out", metavar="FILE", help="write regenerated manifest to FILE")
    ap.add_argument("--in-place", action="store_true", help="overwrite committed tier1.json")
    ap.add_argument("--check", action="store_true",
                    help="byte-compare the regenerated manifest with the committed one; exit 1 on drift")
    args = ap.parse_args()

    if args.run_lean:
        if args.from_lean:
            ap.error("--run-lean and --from-lean are mutually exclusive")
        docs_lean = os.path.join(ROOT, "docs", "lean")
        rel = os.path.relpath(VECTORS_PATH, docs_lean)
        lake = os.environ.get("LAKE", "lake")
        proc = subprocess.run([lake, "env", "lean", "--run", "ExportVectors.lean", rel],
                              cwd=docs_lean, capture_output=True, text=True)
        if proc.returncode != 0:
            sys.stderr.write(proc.stderr)
            raise SystemExit(f"Lean exporter failed with exit code {proc.returncode}")
        tmp = tempfile.NamedTemporaryFile("w", suffix=".tsv", delete=False, encoding="utf-8")
        tmp.write(proc.stdout)
        tmp.close()
        lean_path = tmp.name
    elif args.from_lean:
        lean_path = args.from_lean
    else:
        ap.error("one of --from-lean / --run-lean is required")

    lean_expected = parse_lean_output(lean_path)
    data = rebuild(lean_expected)
    rendered = render(data)

    if args.check:
        with open(VECTORS_PATH, "rb") as fh:
            committed_bytes = fh.read()
        if committed_bytes == rendered.encode("utf-8"):
            print("tier1.json byte-identical: committed manifest matches the Lean "
                  f"exporter output ({len(data['vectors'])} vectors)")
            rc = 0
        else:
            sys.stderr.write("tier1.json DRIFT: regenerated manifest differs from the "
                             "committed one (review the diff, then --in-place to adopt)\n")
            rc = 1
    else:
        rc = 0

    if args.in_place:
        with open(VECTORS_PATH, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(rendered)
        print(f"wrote {VECTORS_PATH}")
    elif args.out:
        with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(rendered)
        print(f"wrote {args.out}")
    else:
        sys.stdout.write(rendered)

    sys.exit(rc)


if __name__ == "__main__":
    main()
