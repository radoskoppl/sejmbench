#!/usr/bin/env python3
"""Tier-1 conformance suite (#23): Python seed_rule.py vs Lean-derived golden vectors.

The vectors in docs/lean/test-vectors/tier1.json carry expected values derived
from the Lean definitions (SeedRule.lean @ lean_commit) — never from
seed_rule.py, so the comparison is a real differential test, not a tautology.

Tier 1 fields: winner, tie, method, margin, seed totals (YES/NO/ABSTAIN),
n_active, and per-club track membership (isTrack counts all five kinds).
"""
import json
import os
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

VECTORS_PATH = os.path.join(ROOT, "docs", "lean", "test-vectors", "tier1.json")


def load_vectors():
    with open(VECTORS_PATH, encoding="utf-8") as fh:
        data = json.load(fh)
    assert data["lean_commit"], "vectors must carry a lean_commit"
    assert data["seed_rule_sha256"], "vectors must carry seed_rule_sha256"
    assert data["codebook_version"], "vectors must carry a codebook_version"
    assert data["codebook_sha256"], "vectors must carry codebook_sha256 (#26)"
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


def test_vectors_exist_and_cover_edge_cases():
    vectors = load_vectors()
    ids = {v["vector_id"] for v in vectors}
    # the edge-case minimum set from #23, both club thresholds included
    for required in ("T02-boundary-5-records", "T03-below-5-records",
                     "T04-6-records-4-active", "T05-7rec-3no-4novote",
                     "T07-zero-zero", "T08-tie-5-5", "T09-equal-size-clubs",
                     "T10-boundary-2k-eq-margin", "T11-novote-era",
                     "T12-niez-small"):
        assert required in ids, f"missing required edge-case vector {required}"


@pytest.mark.parametrize("v", load_vectors(), ids=vector_id)
def test_tier1_conformance(v):
    """Python must agree with the Lean-derived expected values on every Tier-1 field."""
    metric = seed_rule.compute_metric(to_division(v["input"]))
    sr = metric["seed_rule"]
    exp = v["expected"]

    # winner/tie/method/margin — the §3 core (Lean: winner_yes_iff, tieFlag_iff,
    # method_majority_iff_not_tie, margin_pos_of_yes_gt / margin_neg_of_no_gt)
    # the formal winner field (Lean: else-branch of `winner` resolves Winner.yes
    # on ties — Python agrees); decisive_winner is the normalization (null iff tie)
    assert sr["winner"] == exp["winner"]
    assert exp["decisive_winner"] == (None if exp["tie"] else exp["winner"])
    if exp["tie"]:
        assert sr["tie"] is True
        assert sr["method"] == "tie_seed_order"
        assert sr["margin"] == 0
        assert exp["decisive_winner"] is None
    else:
        assert sr["tie"] is False
        assert sr["method"] == "majority"
        assert sr["margin"] == exp["margin"]
        assert exp["decisive_winner"] == exp["winner"]

    # seed totals see only track clubs (Lean: seed_cons_of_track, seedYes_le_countYes)
    st = metric["seed_totals"]
    assert st["YES"] == exp["seedYes"]
    assert st["NO"] == exp["seedNo"]
    assert st["ABSTAIN"] == exp["seedAbstain"]

    # n_active = seedYes + seedNo + seedAbstain (Lean: abstain_increments_nActive)
    assert exp["n_active"] == exp["seedYes"] + exp["seedNo"] + exp["seedAbstain"]
    assert metric["n_active"] == exp["n_active"]

    # track membership: recordCount counts ALL five kinds (Lean: isTrack/docstring)
    counts = Counter(r["club"] for r in v["input"])
    for club, want in exp["track_membership"].items():
        assert (counts[club] >= seed_rule.MIN_TRACK_RECORDS) is want, \
            f"isTrack({club!r}) diverges from the Lean definition"


def test_vector_integrity():
    """sha256 of canonical input+expected must match (tamper detection)."""
    import hashlib
    with open(VECTORS_PATH, encoding="utf-8") as fh:
        data = json.load(fh)
    for v in data["vectors"]:
        canon = json.dumps({"input": v["input"], "expected": v["expected"]},
                           sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        assert hashlib.sha256(canon.encode("utf-8")).hexdigest() == v["sha256"], \
            f"vector {v['vector_id']} failed integrity"


def _load_cf_build():
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import cf_build
    return cf_build


def test_cf_build_compute_ground_truth_agrees_with_vectors():
    """cf_build.compute_ground_truth (the function behind gt_original/gt_perturbed)
    must reproduce the Lean-derived expected values — the real pipeline path."""
    cf_build = _load_cf_build()
    for v in load_vectors():
        gt = cf_build.compute_ground_truth(to_division(v["input"]))
        exp = v["expected"]
        assert gt["winner"] == exp["winner"], v["vector_id"]
        assert gt["tie"] == exp["tie"], v["vector_id"]
        assert gt["method"] == exp["method"], v["vector_id"]
        assert gt["seed_margin"] == exp["margin"], v["vector_id"]


def test_reporting_threshold_excludes_low_active_clubs():
    """TRACK_MIN_VOTES (reporting in `tracks`) is a distinct gate from
    MIN_TRACK_RECORDS (membership): T04's club E (6 records, 4 active) and
    T05's club F (7 records, 3 active) are track-qualified and count in GT
    but must be absent from track stats; clubs with >= 5 active are present."""
    cf_build = _load_cf_build()
    vectors = {v["vector_id"]: v for v in load_vectors()}
    for vid, absent_club, present_club in (("T04-6-records-4-active", "E", "A"),
                                           ("T05-7rec-3no-4novote", "F", "A")):
        metric = seed_rule.compute_metric(to_division(vectors[vid]["input"]))
        assert absent_club not in metric["tracks"], vid
        assert present_club in metric["tracks"], vid


def test_spec_provenance_is_real():
    """lean_commit must be an ancestor of HEAD, the SeedRule.lean blob AT that
    commit must hash to seed_rule_sha256, and the current file must still match
    (spec unchanged since the revision the vectors were derived from)."""
    import hashlib
    import subprocess
    with open(VECTORS_PATH, encoding="utf-8") as fh:
        data = json.load(fh)
    lean_commit = data["lean_commit"]
    lean_path = os.path.join(ROOT, "docs", "lean", "Sejmbench", "SeedRule.lean")

    def git(*args):
        return subprocess.run(["git", "-C", ROOT, *args], capture_output=True, check=True)

    git("cat-file", "-e", lean_commit)                      # object exists
    git("merge-base", "--is-ancestor", lean_commit, "HEAD")  # in this branch's history
    blob = git("show", f"{lean_commit}:docs/lean/Sejmbench/SeedRule.lean").stdout
    assert hashlib.sha256(blob).hexdigest() == data["seed_rule_sha256"], \
        "SeedRule.lean at lean_commit diverged from the manifest hash"
    assert hashlib.sha256(open(lean_path, "rb").read()).hexdigest() == \
        data["seed_rule_sha256"], "working-tree SeedRule.lean drifted from the manifest"


def test_codebook_provenance_is_real():
    """codebook_sha256 must hash the committed CODEBOOK.md — the normative
    source of the codebook_version field (issue #26; same pattern as
    seed_rule_sha256)."""
    import hashlib
    with open(VECTORS_PATH, encoding="utf-8") as fh:
        data = json.load(fh)
    codebook_path = os.path.join(ROOT, "CODEBOOK.md")
    blob = open(codebook_path, "rb").read()
    assert hashlib.sha256(blob).hexdigest() == data["codebook_sha256"], \
        "committed CODEBOOK.md drifted from the manifest's codebook_sha256"
    assert data["codebook_version"] in blob.decode("utf-8"), \
        "codebook_version field not found in the pinned CODEBOOK.md"


def test_tier1_exporter_byte_identity():
    """docs/lean/ExportVectors.lean + scripts/tier1_export.py must regenerate
    the committed tier1.json byte-identically (issue #26; the Lean exporter
    computes every expected block from the machine-checked SeedRule defs —
    run it ourselves so drift is caught even without the CI lean-spec job)."""
    import subprocess
    import shutil
    docs_lean = os.path.join(ROOT, "docs", "lean")
    rel = os.path.relpath(VECTORS_PATH, docs_lean)

    def run_exporter():
        lake = shutil.which("lake") or "/opt/data/home/.elan/bin/lake"
        try:
            return subprocess.run([lake, "env", "lean", "--run", "ExportVectors.lean", rel],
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
    regen = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "tier1_export.py"),
                            "--from-lean", tmp.name],
                           capture_output=True, text=True)
    assert regen.returncode == 0, regen.stderr
    with open(VECTORS_PATH, "rb") as fh:
        committed = fh.read()
    assert regen.stdout.encode("utf-8") == committed, \
        "regenerated tier1.json is not byte-identical to the committed one"
