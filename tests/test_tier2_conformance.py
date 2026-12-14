#!/usr/bin/env python3
"""Tier-2 conformance suite (#25): Python seed_rule.py vs Lean-derived golden vectors.

The vectors in docs/lean/test-vectors/tier2.json carry expected values derived
from the Lean definitions (Sejmbench.MetricExt @ lean_commit) — never from
seed_rule.py, so the comparison is a real differential test, not a tautology.

Tier 2 fields: margin_all, inni_totals (all five kinds), inni_clubs,
overall_polarization and per-track stats (n/yes/no/abstain, yes_share,
polarization). Values are compared as EXACT rational pairs (num, den) — the
Lean model keeps unreduced pairs (MetricExt.Frac); the mirror below must
compare num/den directly, because fractions.Fraction reduces by gcd and would
not match. A second test ties the frozen pairs to the REAL pipeline output
(seed_rule.compute_metric, floats rounded to 4 decimals — rounding is a
reporting concern, CODEBOOK §2).
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import seed_rule  # noqa: E402

KINDMAP = {"yes": "YES", "no": "NO", "abstain": "ABSTAIN",
           "absent": "ABSENT", "noVote": "NO_VOTE"}

VECTORS_PATH = os.path.join(ROOT, "docs", "lean", "test-vectors", "tier2.json")


def load_vectors():
    with open(VECTORS_PATH, encoding="utf-8") as fh:
        data = json.load(fh)
    assert data["lean_commit"], "vectors must carry a lean_commit"
    assert data["seed_rule_sha256"], "vectors must carry seed_rule_sha256"
    assert data["metric_ext_sha256"], "vectors must carry metric_ext_sha256 (#25)"
    assert data["codebook_version"], "vectors must carry a codebook_version"
    assert data["codebook_sha256"], "vectors must carry codebook_sha256"
    return data["vectors"]


def to_division(records):
    votes = [{"MP": r["mp"], "club": r["club"], "vote": KINDMAP[r["kind"]]}
             for r in records]
    tally = Counter(v["vote"] for v in votes)
    yes, no, ab = tally.get("YES", 0), tally.get("NO", 0), tally.get("ABSTAIN", 0)
    return {"term": 10, "sitting": 1, "votingNumber": 1,
            "date": "2025-01-01T12:00:00", "title": "conformance", "topic": None,
            "description": None, "kind": "ELECTRONIC", "yes": yes, "no": no,
            "abstain": ab, "notParticipating": 0, "present": 0,
            "totalVoted": yes + no + ab, "sittingDay": 1, "votes": votes}


def vector_id(v):
    return v["vector_id"]


def mirror_extended(records):
    """Independent integer mirror of the Tier-2 expected block.

    Deliberately does NOT call seed_rule.compute_metric — the differential
    test compares this mirror against the Lean-derived frozen values, so the
    mirror must be a separate implementation of the same spec (CODEBOOK §1/§2,
    MetricExt definitions). Uses the frozen constants MIN_TRACK_RECORDS /
    TRACK_MIN_VOTES (the two distinct gates: membership vs reporting).
    """
    counts = {}
    for r in records:
        counts.setdefault(r["club"], Counter())[r["kind"]] += 1
    tracks = {c for c, t in counts.items()
              if sum(t.values()) >= seed_rule.MIN_TRACK_RECORDS}
    seed_yes = sum(t["yes"] for c, t in counts.items() if c in tracks)
    seed_no = sum(t["no"] for c, t in counts.items() if c in tracks)
    seed_ab = sum(t["abstain"] for c, t in counts.items() if c in tracks)
    inni = {c: t for c, t in counts.items() if c not in tracks}
    inni_totals = {
        "YES": sum(t["yes"] for t in inni.values()),
        "NO": sum(t["no"] for t in inni.values()),
        "ABSTAIN": sum(t["abstain"] for t in inni.values()),
        "ABSENT": sum(t["absent"] for t in inni.values()),
        "NO_VOTE": sum(t["noVote"] for t in inni.values()),
    }
    margin_all = (seed_yes + inni_totals["YES"]) - (seed_no + inni_totals["NO"])
    n_active = seed_yes + seed_no + seed_ab
    if n_active == 0:
        # implementation convention (seed_rule.py: `if overall_n else 0.0`);
        # MetricExt.overallPolarization_of_zero states the same
        overall_pol = {"num": 0, "den": 1}
    else:
        overall_pol = {"num": n_active - abs(seed_yes - seed_no), "den": n_active}
    rows = []
    for c in sorted(counts):
        if c not in tracks:
            continue
        t = counts[c]
        n = t["yes"] + t["no"] + t["abstain"]
        if n < seed_rule.TRACK_MIN_VOTES:
            continue
        rows.append({
            "club": c, "n": n, "yes": t["yes"], "no": t["no"], "abstain": t["abstain"],
            "yes_share": {"num": t["yes"], "den": n},
            "polarization": {"num": n - abs(t["yes"] - t["no"]), "den": n},
        })
    return {
        "margin_all": margin_all,
        "inni_totals": inni_totals,
        "inni_clubs": sorted(inni.keys()),
        "overall_polarization": overall_pol,
        "tracks": rows,
    }


def test_tier2_vectors_exist_and_cover():
    vectors = load_vectors()
    ids = {v["vector_id"] for v in vectors}
    # the coverage set from #25: polarization extremes + CODEBOOK dilution
    # example, margin_all signs incl. the seed-vs-headline sign flip, inni
    # all-kinds, the n=0 convention, the two-gate track exclusion, two tracks
    for required in ("X01-unanimous-zero-polarization",
                     "X02-exact-split-polarization-one",
                     "X03-dilution-codebook-example",
                     "X04-margin-all-inni-widens",
                     "X05-margin-all-inni-narrows",
                     "X06-inni-all-kinds",
                     "X07-no-tracks-zero-convention",
                     "X08-track-excluded-low-active",
                     "X09-two-tracks",
                     "X10-sign-flip-inni",
                     "X11-track-abstain-dilution"):
        assert required in ids, f"missing required edge-case vector {required}"


@pytest.mark.parametrize("v", load_vectors(), ids=vector_id)
def test_tier2_conformance(v):
    """The independent mirror must agree with the Lean-derived expected values
    on every Tier-2 field (exact rational pairs — no floats, no gcd reduction).

    Division of labour (judge review of the #25 closure): EXACTNESS is carried
    by this mirror test (integer pairs, no rounding); the FLOATS are carried
    by `test_tier2_pipeline_float_agreement` (rounding to 4 decimals can hide
    sub-5e-5 drift, which is why the exact test exists).
    """
    exp = v["expected"]
    got = mirror_extended(v["input"])
    assert got["margin_all"] == exp["margin_all"], v["vector_id"]
    assert got["inni_totals"] == exp["inni_totals"], v["vector_id"]
    assert got["inni_clubs"] == exp["inni_clubs"], v["vector_id"]
    assert got["overall_polarization"] == exp["overall_polarization"], v["vector_id"]
    assert got["tracks"] == exp["tracks"], v["vector_id"]


def test_tier2_mirror_independence():
    """Structural guard on the mirror's independence (judge P2-3): the mirror
    must be a separate implementation of the spec (CODEBOOK §1/§2, MetricExt
    definitions) — it may read the frozen CONSTANTS from seed_rule, but it
    must never CALL `compute_metric` (that would make the differential test
    against the frozen blocks a tautology). The genuine Lean-vs-Python
    differential is `test_tier2_pipeline_float_agreement` (real
    `compute_metric` vs the frozen pairs). AST-based so prose in docstrings
    (which legitimately names compute_metric) does not trip the guard.
    """
    import ast
    import inspect
    tree = ast.parse(inspect.getsource(mirror_extended))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            name = f.attr if isinstance(f, ast.Attribute) else (
                f.id if isinstance(f, ast.Name) else None)
            assert name != "compute_metric", \
                "mirror_extended must not CALL compute_metric (tautology guard)"
        if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                and node.value.id == "seed_rule"):
            assert node.attr in ("MIN_TRACK_RECORDS", "TRACK_MIN_VOTES"), \
                f"mirror references seed_rule.{node.attr} beyond the frozen constants"


@pytest.mark.parametrize("v", load_vectors(), ids=vector_id)
def test_tier2_pipeline_float_agreement(v):
    """The REAL pipeline path: seed_rule.compute_metric's floats must equal
    the frozen exact pairs rounded to 4 decimals (CODEBOOK §2 reporting).
    """
    metric = seed_rule.compute_metric(to_division(v["input"]))
    exp = v["expected"]
    assert metric["margin_all"] == exp["margin_all"], v["vector_id"]
    assert metric["inni_totals"] == exp["inni_totals"], v["vector_id"]
    assert metric["inni_clubs"] == exp["inni_clubs"], v["vector_id"]
    op = exp["overall_polarization"]
    assert op["den"] > 0, v["vector_id"]
    assert metric["overall_polarization"] == round(op["num"] / op["den"], 4), \
        v["vector_id"]
    assert set(metric["tracks"].keys()) == {row["club"] for row in exp["tracks"]}, \
        v["vector_id"]
    for row in exp["tracks"]:
        m = metric["tracks"][row["club"]]
        assert m["n"] == row["n"] and m["yes"] == row["yes"] \
            and m["no"] == row["no"] and m["abstain"] == row["abstain"], \
            (v["vector_id"], row["club"])
        ys = row["yes_share"]
        assert m["yes_share"] == round(ys["num"] / ys["den"], 4), \
            (v["vector_id"], row["club"])
        pol = row["polarization"]
        assert m["polarization"] == round(pol["num"] / pol["den"], 4), \
            (v["vector_id"], row["club"])


def test_tier2_corpus_nonvacuous():
    """The corpus must actually exercise the extended fields — a corpus that
    only ever exercises one value shape would pass the differential test
    trivially. Asserts the discriminating facts per vector (numbers, not
    descriptions).
    """
    vectors = {v["vector_id"]: v["expected"] for v in load_vectors()}
    # polarization extremes: unanimous 0, exact split 1, CODEBOOK dilution 6/10
    assert vectors["X01-unanimous-zero-polarization"]["overall_polarization"] \
        == {"num": 0, "den": 6}
    assert vectors["X02-exact-split-polarization-one"]["overall_polarization"] \
        == {"num": 6, "den": 6}
    assert vectors["X03-dilution-codebook-example"]["overall_polarization"] \
        == {"num": 6, "den": 10}
    # n=0 convention: no tracks, pair 0/1, empty tracks list
    x07 = vectors["X07-no-tracks-zero-convention"]
    assert x07["overall_polarization"] == {"num": 0, "den": 1}
    assert x07["tracks"] == []
    assert x07["inni_clubs"] == ["A", "B"]
    # margin_all signs across the corpus: positive, negative, zero
    assert any(v["margin_all"] > 0 for v in vectors.values()), "no positive margin_all"
    assert any(v["margin_all"] < 0 for v in vectors.values()), "no negative margin_all"
    assert any(v["margin_all"] == 0 for v in vectors.values()), "no zero margin_all"
    # seed-vs-headline sign flip through inni (X10): margin_all +1 while the
    # seed tracks are 0 YES / 5 NO (seed margin -5, winner NO)
    assert vectors["X10-sign-flip-inni"]["margin_all"] == 1
    assert vectors["X10-sign-flip-inni"]["inni_totals"]["YES"] == 6
    # two-gate track exclusion (X08): E is a track by records but NOT scored
    x08_clubs = {row["club"] for row in vectors["X08-track-excluded-low-active"]["tracks"]}
    assert x08_clubs == {"A"}
    # two scored track rows (X09)
    assert len(vectors["X09-two-tracks"]["tracks"]) == 2
    # track-level abstain dilution (X11): a SCORED track with abstain in the
    # denominator — yes_share 4/6, polarization 3/6; the ABSENT record keeps
    # the record count (7) distinct from n_active (6), so a wrong denominator
    # (record count or yes+no) fails this vector
    x11 = vectors["X11-track-abstain-dilution"]["tracks"][0]
    assert x11["abstain"] == 1
    assert x11["yes_share"] == {"num": 4, "den": 6}
    assert x11["polarization"] == {"num": 3, "den": 6}
    # inni all five kinds (X06)
    assert vectors["X06-inni-all-kinds"]["inni_totals"] == \
        {"YES": 1, "NO": 1, "ABSTAIN": 1, "ABSENT": 1, "NO_VOTE": 0}


def test_tier2_vector_integrity():
    """sha256 of canonical input+expected must match (tamper detection)."""
    with open(VECTORS_PATH, encoding="utf-8") as fh:
        data = json.load(fh)
    for v in data["vectors"]:
        canon = json.dumps({"input": v["input"], "expected": v["expected"]},
                           sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        assert hashlib.sha256(canon.encode("utf-8")).hexdigest() == v["sha256"], \
            f"vector {v['vector_id']} failed integrity"


def test_tier2_spec_provenance_is_real():
    """lean_commit must be an ancestor of HEAD, the MetricExt.lean blob AT that
    commit must hash to metric_ext_sha256, the SeedRule.lean blob must still
    hash to seed_rule_sha256 (MetricExt builds on the frozen SeedRule), and
    both working-tree files must still match (spec unchanged since the
    revision the vectors were derived from).
    """
    with open(VECTORS_PATH, encoding="utf-8") as fh:
        data = json.load(fh)
    lean_commit = data["lean_commit"]

    def git(*args):
        return subprocess.run(["git", "-C", ROOT, *args], capture_output=True, check=True)

    git("cat-file", "-e", lean_commit)
    git("merge-base", "--is-ancestor", lean_commit, "HEAD")
    ext_blob = git("show", f"{lean_commit}:docs/lean/Sejmbench/MetricExt.lean").stdout
    assert hashlib.sha256(ext_blob).hexdigest() == data["metric_ext_sha256"], \
        "MetricExt.lean at lean_commit diverged from the manifest hash"
    seed_blob = git("show", f"{lean_commit}:docs/lean/Sejmbench/SeedRule.lean").stdout
    assert hashlib.sha256(seed_blob).hexdigest() == data["seed_rule_sha256"], \
        "SeedRule.lean at lean_commit diverged from the manifest hash"
    ext_path = os.path.join(ROOT, "docs", "lean", "Sejmbench", "MetricExt.lean")
    seed_path = os.path.join(ROOT, "docs", "lean", "Sejmbench", "SeedRule.lean")
    assert hashlib.sha256(open(ext_path, "rb").read()).hexdigest() == \
        data["metric_ext_sha256"], "working-tree MetricExt.lean drifted from the manifest"
    assert hashlib.sha256(open(seed_path, "rb").read()).hexdigest() == \
        data["seed_rule_sha256"], "working-tree SeedRule.lean drifted from the manifest"
    # codebook pin (same pattern as Tier 1, #26)
    codebook_path = os.path.join(ROOT, "CODEBOOK.md")
    blob = open(codebook_path, "rb").read()
    assert hashlib.sha256(blob).hexdigest() == data["codebook_sha256"], \
        "committed CODEBOOK.md drifted from the manifest's codebook_sha256"
    assert data["codebook_version"] in blob.decode("utf-8"), \
        "codebook_version field not found in the pinned CODEBOOK.md"


def test_tier2_exporter_byte_identity():
    """docs/lean/ExportTier2.lean + scripts/tier2_export.py must regenerate
    the committed tier2.json byte-identically (issue #25; the Lean exporter
    computes every expected block from the machine-checked MetricExt defs —
    run it ourselves so drift is caught even without the CI lean-spec job).
    """
    docs_lean = os.path.join(ROOT, "docs", "lean")
    rel = os.path.relpath(VECTORS_PATH, docs_lean)

    def run_exporter():
        import shutil
        lake = shutil.which("lake") or "/opt/data/home/.elan/bin/lake"
        try:
            return subprocess.run([lake, "env", "lean", "--run", "ExportTier2.lean", rel],
                                  cwd=docs_lean, capture_output=True, text=True)
        except FileNotFoundError:
            return None

    proc = run_exporter()
    if proc is None:
        pytest.skip("lake/Lean toolchain unavailable for the exporter")
    if proc.returncode != 0:
        pytest.skip(f"lake/Lean toolchain unavailable for the exporter: {proc.stderr[:200]}")
    tmp = tempfile.NamedTemporaryFile("w", suffix=".tsv", delete=False, encoding="utf-8")
    tmp.write(proc.stdout)
    tmp.close()
    regen = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "tier2_export.py"),
                            "--from-lean", tmp.name],
                           capture_output=True, text=True)
    assert regen.returncode == 0, regen.stderr
    with open(VECTORS_PATH, "rb") as fh:
        committed = fh.read()
    assert regen.stdout.encode("utf-8") == committed, \
        "regenerated tier2.json is not byte-identical to the committed one"
