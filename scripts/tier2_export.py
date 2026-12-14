#!/usr/bin/env python3
"""Tier-2 vector canonicalizer (issue #25): Lean exporter output -> tier2.json.

The Lean exporter (`docs/lean/ExportTier2.lean`) computes every vector's
`expected` block directly from the machine-checked `Sejmbench.MetricExt`
definitions (marginAll / inniYes..inniNoVote / inniClubs / overallPolarization
/ scoredTracks / trackYesShare / trackPolarization) and prints
`<vector_id>\t<compact expected JSON>` per vector. This script is the
canonicalizer: it rebuilds `docs/lean/test-vectors/tier2.json` from the
committed manifest (descriptions, inputs, key order and provenance fields are
preserved verbatim) with the Lean-computed expected blocks spliced in,
recomputes every vector's integrity sha256 (canonical `{"input","expected"}`,
sort_keys, ensure_ascii=False, compact separators) and pins the provenance
hashes (`seed_rule_sha256`, `metric_ext_sha256`, `codebook_sha256`).

Modes (same contract as the Tier-1 canonicalizer, `tier1_export.py`):
  --from-lean FILE   rebuild the manifest from the Lean exporter output FILE
  --run-lean         instead of --from-lean, run the Lean exporter ourselves
                     (`lake env lean --run ExportTier2.lean
                     test-vectors/tier2.json` in docs/lean; lake on PATH)
  --out FILE         write the regenerated manifest to FILE (default: stdout
                     unless --in-place)
  --in-place         overwrite the committed tier2.json with the regenerated one
  --check            after regenerating, byte-compare with the committed
                     tier2.json and exit 1 on drift (CI gate: regenerate +
                     byte-identity; the diff of a legit change must be reviewed)

Determinism: the output is a pure function of the Lean exporter output plus
the committed manifest's non-expected fields. `lean_commit` is carried over
from the committed manifest; the exporter derives expected values from the
working-tree MetricExt.lean, which must still hash to the pinned
`metric_ext_sha256` — drift is a loud error, telling the maintainer to
refresh provenance explicitly. Same for `seed_rule_sha256` (MetricExt builds
on the frozen SeedRule; the Tier-1 pin must not move silently).

Validation of the Lean-emitted expected blocks (strict types — bool/int are
not interchangeable, mirroring the Python mirror's `type(x) is int`):
  - margin_all: strict int;
  - inni_totals: dict with exactly the five keys YES/NO/ABSTAIN/ABSENT/
    NO_VOTE (in that order), all strict int;
  - inni_clubs: list of strings, sorted, no duplicates;
  - overall_polarization: {"num": int, "den": int};
  - tracks: list of rows {"club": str, "n"/"yes"/"no"/"abstain": int,
    "yes_share"/"polarization": {"num": int, "den": int}}, clubs sorted and
    unique, and per row the internal consistency that the Lean definitions
    guarantee: n == yes + no + abstain, yes_share == (yes, n),
    polarization == (n - |yes - no|, n).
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
VECTORS_PATH = os.path.join(ROOT, "docs", "lean", "test-vectors", "tier2.json")
SEEDRULE_PATH = os.path.join(ROOT, "docs", "lean", "Sejmbench", "SeedRule.lean")
METRICEXT_PATH = os.path.join(ROOT, "docs", "lean", "Sejmbench", "MetricExt.lean")
CODEBOOK_PATH = os.path.join(ROOT, "CODEBOOK.md")

EXPECTED_KEYS = ["margin_all", "inni_totals", "inni_clubs",
                 "overall_polarization", "tracks"]
INNI_KEYS = ["YES", "NO", "ABSTAIN", "ABSENT", "NO_VOTE"]
TRACK_ROW_KEYS = ["club", "n", "yes", "no", "abstain", "yes_share", "polarization"]
FRAC_KEYS = ["num", "den"]


def sha256_file(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def load_committed():
    with open(VECTORS_PATH, encoding="utf-8") as fh:
        return json.load(fh, object_pairs_hook=dict)


def _check_frac(vid, where, frac):
    if not isinstance(frac, dict) or list(frac.keys()) != FRAC_KEYS:
        raise SystemExit(f"{vid}: {where} must be a dict with keys {FRAC_KEYS}, "
                         f"got {frac!r}")
    for k in FRAC_KEYS:
        if type(frac[k]) is not int:
            raise SystemExit(f"{vid}: {where}.{k} must be an int, got {frac[k]!r}")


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
            if type(exp["margin_all"]) is not int:
                raise SystemExit(f"{vid}: margin_all must be an int, got {exp['margin_all']!r}")
            it = exp["inni_totals"]
            if not isinstance(it, dict) or list(it.keys()) != INNI_KEYS:
                raise SystemExit(f"{vid}: inni_totals must have keys {INNI_KEYS}, got {it!r}")
            for k in INNI_KEYS:
                if type(it[k]) is not int:
                    raise SystemExit(f"{vid}: inni_totals.{k} must be an int, got {it[k]!r}")
            ic = exp["inni_clubs"]
            if not isinstance(ic, list) or any(type(c) is not str for c in ic):
                raise SystemExit(f"{vid}: inni_clubs must be a list of strings, got {ic!r}")
            if ic != sorted(ic) or len(ic) != len(set(ic)):
                raise SystemExit(f"{vid}: inni_clubs must be sorted and duplicate-free, got {ic!r}")
            _check_frac(vid, "overall_polarization", exp["overall_polarization"])
            tr = exp["tracks"]
            if not isinstance(tr, list):
                raise SystemExit(f"{vid}: tracks must be a list, got {tr!r}")
            clubs = []
            for row in tr:
                if not isinstance(row, dict) or list(row.keys()) != TRACK_ROW_KEYS:
                    raise SystemExit(f"{vid}: track row must have keys {TRACK_ROW_KEYS}, "
                                     f"got {row!r}")
                if type(row["club"]) is not str:
                    raise SystemExit(f"{vid}: track club must be a string, got {row['club']!r}")
                for k in ("n", "yes", "no", "abstain"):
                    if type(row[k]) is not int:
                        raise SystemExit(f"{vid}: track {row['club']!r} field {k} "
                                         f"must be an int, got {row[k]!r}")
                _check_frac(vid, f"track {row['club']!r} yes_share", row["yes_share"])
                _check_frac(vid, f"track {row['club']!r} polarization", row["polarization"])
                # internal consistency the Lean definitions guarantee
                if row["n"] != row["yes"] + row["no"] + row["abstain"]:
                    raise SystemExit(f"{vid}: track {row['club']!r} n != yes+no+abstain")
                if row["yes_share"] != {"num": row["yes"], "den": row["n"]}:
                    raise SystemExit(f"{vid}: track {row['club']!r} yes_share != (yes, n)")
                want_pol = {"num": row["n"] - abs(row["yes"] - row["no"]), "den": row["n"]}
                if row["polarization"] != want_pol:
                    raise SystemExit(f"{vid}: track {row['club']!r} polarization != "
                                     f"(n - |yes-no|, n), want {want_pol}")
                clubs.append(row["club"])
            if clubs != sorted(clubs) or len(clubs) != len(set(clubs)):
                raise SystemExit(f"{vid}: track clubs must be sorted and duplicate-free, "
                                 f"got {clubs!r}")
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
        raise SystemExit(f"vector id mismatch: lean={sorted(lean_expected)} "
                         f"committed={sorted(committed_ids)}")
    if committed.get("seed_rule_sha256") != sha256_file(SEEDRULE_PATH):
        raise SystemExit("working-tree SeedRule.lean drifted from the manifest's "
                         "seed_rule_sha256; refresh provenance explicitly before "
                         "regenerating")
    if committed.get("metric_ext_sha256") != sha256_file(METRICEXT_PATH):
        raise SystemExit("working-tree MetricExt.lean drifted from the manifest's "
                         "metric_ext_sha256; refresh provenance explicitly before "
                         "regenerating")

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
    data["metric_ext_sha256"] = sha256_file(METRICEXT_PATH)
    return data


def render(data):
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def main():
    ap = argparse.ArgumentParser(
        description="Tier-2 vector canonicalizer: Lean exporter output -> tier2.json")
    ap.add_argument("--from-lean", metavar="FILE", help="Lean exporter output (TSV lines)")
    ap.add_argument("--run-lean", action="store_true",
                    help="run the Lean exporter via lake instead of --from-lean")
    ap.add_argument("--out", metavar="FILE", help="write regenerated manifest to FILE")
    ap.add_argument("--in-place", action="store_true", help="overwrite committed tier2.json")
    ap.add_argument("--check", action="store_true",
                    help="byte-compare the regenerated manifest with the committed one; "
                         "exit 1 on drift")
    args = ap.parse_args()

    if args.run_lean:
        if args.from_lean:
            ap.error("--run-lean and --from-lean are mutually exclusive")
        docs_lean = os.path.join(ROOT, "docs", "lean")
        rel = os.path.relpath(VECTORS_PATH, docs_lean)
        lake = os.environ.get("LAKE", "lake")
        proc = subprocess.run([lake, "env", "lean", "--run", "ExportTier2.lean", rel],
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
            print(f"tier2.json byte-identical: committed manifest matches the Lean "
                  f"exporter output ({len(data['vectors'])} vectors)")
            rc = 0
        else:
            sys.stderr.write("tier2.json DRIFT: regenerated manifest differs from the "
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
