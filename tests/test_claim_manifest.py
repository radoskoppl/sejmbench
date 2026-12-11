"""Commit-C teeth: fixture manifest, balance report and the leakage gate
(claimverify/0.1, issue #3 phase 1).

The committed artifacts (``fixtures/claimverify/{manifest,balance}.json``)
are pinned by ``scripts/claim_build.py --check`` in CI; these tests pin the
CONTRACT of those artifacts, not their bytes:

- header provenance fields present and the GT-stream sha256 matches the
  live file (the pin chain of design section 2);
- every claim's ``input_digest`` is the sha256 of the canonical form of its
  own ``lane_input`` and its verdict reproduces by direct verdict-function
  call (sampled -- the full recompute property lives in commit B's tests);
- the balance cross-foots: per-cell sums == claim totals, full-stream
  flip-inversion expectation holds, every not_decidable source present,
  empty-cell reasons within the frozen vocabulary;
- the leakage gate passes on the committed manifest and FAILS on a
  constructed leaking set (both directions of the gate, amendment C-1).
"""

import gzip
import hashlib
import json
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import claim_build as cb  # noqa: E402
import claim_leakage_check as cl  # noqa: E402
import claim_verify as cv  # noqa: E402

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = os.path.join(REPO_ROOT, "fixtures", "claimverify",
                        "manifest.json")
BALANCE = os.path.join(REPO_ROOT, "fixtures", "claimverify", "balance.json")


def _load_manifest():
    with open(MANIFEST, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _load_balance():
    with open(BALANCE, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _gt_sha():
    h = hashlib.sha256()
    with open(os.path.join(REPO_ROOT, "docs", "population",
                           "gt-full.jsonl.gz"), "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Manifest header + per-claim contract
# ---------------------------------------------------------------------------

def test_manifest_header_provenance():
    header = _load_manifest()["header"]
    assert header["lane"] == "claimverify"
    assert header["schema_version"] == "0.1"
    assert header["gt_stream"].endswith("gt-full.jsonl.gz")
    assert header["gt_stream_sha256"] == _gt_sha()
    for field in ("builder_sha256", "generator_sha256",
                  "generation_params", "verify_provenance",
                  "generator_commit_note"):
        assert header[field], "empty provenance field: %s" % field
    params = header["generation_params"]
    assert params["seed"] == cv.DEFAULT_SEED
    assert params["manifest_rows"] == cb.DEFAULT_ROWS


def test_claim_input_digest_and_verdict_recompute():
    data = _load_manifest()
    claims = data["claims"]
    assert data["header"]["claim_count"] == len(claims) > 0
    # ids unique, verdicts in the frozen enum, digests match the own payload
    ids = set()
    for claim in claims:
        assert claim["claim_id"] not in ids
        ids.add(claim["claim_id"])
        assert claim["verdict"] in cv.VERDICTS
        digest = hashlib.sha256(
            cb.canonical_json(claim["lane_input"]).encode("utf-8")
        ).hexdigest()
        assert digest == claim["input_digest"]
        assert claim["lane_input"]["claim_text"] == claim["nl"]
    # verdict recompute on a deterministic sample (BAD_REF rows are absent
    # from the GT map by construction -- the lane input says so itself)
    rows_by_id = {}
    with gzip.open(os.path.join(REPO_ROOT, "docs", "population",
                                "gt-full.jsonl.gz"), "rt",
                   encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            rows_by_id[r["id"]] = r
    sample = claims[:: max(1, len(claims) // 120)]
    for claim in sample:
        row = rows_by_id.get(claim["form"]["div"])
        verdict, source = cv.verdict_of(row, claim["template"],
                                        claim["form"])
        assert verdict == claim["verdict"]
        assert source == claim["nd_source"]
        agg = claim["lane_input"]["aggregate"]
        if row is None:
            assert claim["lane_input"]["bad_ref"] and agg is None
        else:
            assert agg["margin_all"] == row["metric"]["margin_all"]
            assert agg["tracks"] == row["metric"]["tracks"]


def test_manifest_covers_every_applicable_cell():
    data = _load_manifest()
    seen = set()
    for claim in data["claims"]:
        seen.add((claim["template"], claim["perturbation"]))
    for template, per in cv.APPLICABILITY.items():
        for perturbation, applicable in per.items():
            if applicable:
                assert (template, perturbation) in seen, (
                    "applicable cell empty in manifest: %s/%s"
                    % (template, perturbation))


# ---------------------------------------------------------------------------
# Balance report: cross-foot + section 5 expectations
# ---------------------------------------------------------------------------

def _cell_total(cells, template, perturbation):
    return sum(cells[template][perturbation].values())


def test_balance_crossfoot_and_expectations():
    balance = _load_balance()
    full = balance["full_stream"]
    mani = balance["manifest"]

    assert full["rows"] > mani["claims"]
    # manifest cross-foot: per-cell sums == claim count; per-template too
    total = 0
    for template, per in mani["verdicts"].items():
        for perturbation, dist in per.items():
            total += sum(dist.values())
    assert total == mani["claims"] == _load_manifest()["header"][
        "claim_count"]

    # section 5 expectation: FLIP inverts supported -> refuted, full stream
    flip = full["flip_inversion"]
    assert flip["pairs"] > 0 and flip["violations"] == 0 and flip["holds"]

    # refuted mass must NOT come from CROSS_DIV alone (judge P2-1): the
    # FLIP / CLUB_SWAP / COUNT_OFF cells carry refuted claims too
    refuted_by_pert = {}
    for template, per in full["verdicts"].items():
        for perturbation, dist in per.items():
            refuted_by_pert.setdefault(perturbation, 0)
            refuted_by_pert[perturbation] += dist.get("refuted", 0)
    for perturbation in ("FLIP", "CLUB_SWAP", "COUNT_OFF", "CROSS_DIV"):
        assert refuted_by_pert.get(perturbation, 0) > 0, (
            "no refuted mass in %s" % perturbation)

    # all three not_decidable sources realized, empty reasons in vocabulary
    assert set(full["nd_sources"]) == set(cv.ND_SOURCES)
    for template, per in full["verdicts"].items():
        for perturbation, dist in per.items():
            for key in dist:
                if key.startswith("empty:"):
                    assert key[len("empty:"):] in cv.EMPTY_REASONS
                else:
                    assert key in cv.VERDICTS


def test_balance_stream_tally_matches_generator_on_sample():
    """The full-stream tally must agree with the real generator on a slice:
    run cv.generate on 40 stride rows and compare per-cell verdict counts
    against a direct recount (guards a tally/generator drift)."""
    import random
    with gzip.open(os.path.join(REPO_ROOT, "docs", "population",
                                "gt-full.jsonl.gz"), "rt",
                   encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh]
    rng = random.Random(5)
    slice_rows = [rows[i] for i in
                  sorted(rng.sample(range(len(rows)), 40))]
    claims, _skipped = cv.generate(slice_rows, seed=cv.DEFAULT_SEED)
    counted = {}
    for claim in claims:
        key = (claim["template"], claim["perturbation"], claim["verdict"])
        counted[key] = counted.get(key, 0) + 1
    # recount via the builder's tally path on the same slice
    cells = cb._blank_cells()
    for index in range(len(slice_rows)):
        for template in cv.TEMPLATES:
            for perturbation in cv.PERTURBATIONS:
                if not cv.APPLICABILITY[template][perturbation]:
                    continue
                claim, reason = cv._build_claim(
                    slice_rows, index, template, perturbation,
                    cv.DEFAULT_SEED)
                if claim is None:
                    cb._tally(cells, template, perturbation,
                              "empty:%s" % reason)
                else:
                    cb._tally(cells, template, perturbation,
                              claim["verdict"])
    for (template, perturbation, verdict), n in counted.items():
        assert cells[template][perturbation].get(verdict, 0) == n, (
            "tally drift at %s/%s/%s" % (template, perturbation, verdict))


# ---------------------------------------------------------------------------
# Determinism of the shipped artifacts
# ---------------------------------------------------------------------------

def test_builder_deterministic():
    header, balance, claims = cb.build_all()
    assert cb.dumps_manifest(header, claims) == \
        open(MANIFEST, "r", encoding="utf-8").read()
    assert cb.dumps_balance(balance) == \
        open(BALANCE, "r", encoding="utf-8").read()


def test_builder_check_mode(tmp_path):
    # check() passes on the committed artifacts and detects a tampered byte
    assert cb.check() == 0
    text = open(BALANCE, "r", encoding="utf-8").read()
    tampered = text.replace('"claimverify"', '"claimverifyX"', 1)
    assert tampered != text
    with open(BALANCE, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(tampered)
    try:
        assert cb.check() == 1
    finally:
        with open(BALANCE, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    assert cb.check() == 0


# ---------------------------------------------------------------------------
# Leakage gate: both directions (pass on the real manifest, fail on a
# constructed leaking set), amendment C-1 marker normalization
# ---------------------------------------------------------------------------

def _synthetic_claims(pairs):
    return [{"nl": text, "verdict": verdict, "template": "T"}
            for text, verdict in pairs]


def test_leakage_gate_passes_on_committed_manifest():
    ok, lines = cl.run(MANIFEST)
    assert ok
    assert len(lines) == len(cl.SPLIT_SEEDS)


def test_leakage_gate_fails_on_leaking_set():
    # token perfectly predictive inside one template, majority ~ 50/50:
    # the gate must FIRE (this is the direction the freeze protects)
    pairs = []
    for i in range(120):
        pairs.append(("zeta item %d" % i, "supported"))
        pairs.append(("omega item %d" % i, "refuted"))
    # run() reads a file; write the synthetic manifest to tmp
    import tempfile
    fd, path = tempfile.mkstemp(suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"claims": _synthetic_claims(pairs)}, fh)
        ok, lines = cl.run(path)
    finally:
        os.unlink(path)
    assert not ok
    assert len(lines) == len(cl.SPLIT_SEEDS)


def test_leakage_marker_normalization():
    # amendment C-1: the structural marker must not reach the features
    a = cl.features("Division term3-s1-v1~badref ended with outcome YES.")
    b = cl.features("Division term3-s1-v1 ended with outcome YES.")
    assert a == b
    # ...while the raw (marker-inclusive) view keeps it, transparency only
    assert cl.raw_features(
        "Division term3-s1-v1~badref ended.") != cl.raw_features(
        "Division term3-s1-v1 ended.")


def test_cell_minimum_helper_positive_and_negative():
    # 15.6(2) enforcement: committed manifest satisfies the frozen minimum
    with open(MANIFEST, "r", encoding="utf-8") as fh:
        claims = json.load(fh)["claims"]
    assert cb.cell_minimum_violations(claims) == []
    # negative control: a synthetic manifest far below the threshold must
    # be flagged per applicable cell (the gate has a failing direction)
    sparse = [{"template": t, "perturbation": p, "verdict": "supported",
               "nd_source": None}
              for t in cv.TEMPLATES for p in cv.PERTURBATIONS
              if cv.APPLICABILITY[t][p]
              for _ in range(3)]
    bad = cb.cell_minimum_violations(sparse)
    assert bad and all(entry.endswith("=3") or entry.endswith("=0")
                       for entry in bad)
    assert len(bad) == sum(1 for t in cv.TEMPLATES
                           for p in cv.PERTURBATIONS
                           if cv.APPLICABILITY[t][p])


def test_leakage_amendment_c1_raw_premise():
    # amendment C-1 premise, checkable: on the committed manifest the
    # MARKER-INCLUSIVE NB (the transparency number, gate-external) exceeds
    # the frozen margin over the per-template majority baseline on at
    # least one pinned split seed -- independently recomputed here from
    # the module primitives, not from run()'s printed lines.
    with open(MANIFEST, "r", encoding="utf-8") as fh:
        claims = json.load(fh)["claims"]
    feats = [(cl.features(c["nl"]), c["verdict"], c["template"])
             for c in claims]
    raw = [(cl.raw_features(c["nl"]), c["verdict"]) for c in claims]
    exceeding = 0
    for seed in cl.SPLIT_SEEDS:
        train_idx, test_idx = cl.stratified_split(claims, seed)
        nb_raw = cl.NB()
        nb_raw.fit([(raw[i][0], raw[i][1]) for i in train_idx])
        per_template = defaultdict(Counter)
        for i in train_idx:
            per_template[feats[i][2]][feats[i][1]] += 1
        maj = {t: c.most_common(1)[0][0] for t, c in per_template.items()}
        raw_hit = base_hit = 0
        for i in test_idx:
            if nb_raw.predict(raw[i][0]) == raw[i][1]:
                raw_hit += 1
            if maj[feats[i][2]] == feats[i][1]:
                base_hit += 1
        if raw_hit / len(test_idx) - base_hit / len(test_idx) > cl.MARGIN:
            exceeding += 1
    assert exceeding >= 1
