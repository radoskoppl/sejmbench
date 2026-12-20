"""Tests for the SejmBench harness scorer (issue #4).

Pinned constants (PROMPT_HASH, SET_HASH) are version events: changing the
reference prompt template or the fixture set changes them by design, and the
assertions here make that loud rather than silent.
"""

import argparse
import copy
import importlib.util
import json
import os

import pytest

import scoring
import seed_rule

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PROMPT_HASH = "75dca1f188e01cfe041b269ce83700cf29af1b3dd9d2cacebf9bda38ce9dbf91"
# v0.3.1 (2026-11-22): two curated club-split fixtures added per CODEBOOK §11
# (issue #1 club-identity PR) — 50 -> 52 items, set hash moves accordingly.
SET_HASH = "1c9bd94a557c05a36ca5b7b5a67bf5ed45b018e0894ec47ef420840beb9afcdd"
LANDSLIDE = "term10-s1-v2-landslide.json"
TIGHT = "term10-s6-v14-tight.json"


@pytest.fixture(scope="module")
def manifest():
    return scoring.load_manifest(ROOT)


@pytest.fixture(scope="module")
def fixtures(manifest):
    return {LANDSLIDE: scoring.load_fixture(ROOT, LANDSLIDE, manifest),
            TIGHT: scoring.load_fixture(ROOT, TIGHT, manifest)}


def item(fixture, raw_output, **extra):
    base = {"model": "test-model", "date": "2026-10-28", "temperature": 0,
            "prompt_hash": PROMPT_HASH, "declared_cutoff": "unknown",
            "raw_output": raw_output, "fixture": fixture, "_path": f"<test:{fixture}>"}
    base.update(extra)
    return base


def meta_for(fixtures_dict, manifest):
    return {
        "benchmark_version": "0.3", "metric_version": "0.3", "harness_version": "test",
        "set": "public", "set_hash": scoring.canonical_set_hash(manifest, files=list(fixtures_dict)),
        "fixture_entries": {os.path.basename(e["file"]): e for e in manifest["fixtures"]},
        "model": {"id": "test-model", "provider": "test", "revision": "rev-1",
                  "identity_mutable_alias": False, "call_date": "2026-10-28",
                  "decoding": {"temperature": 0},
                  "identity": {"weights_sha256": "unknown (test fixture)",
                               "tokenizer": "test", "quantization": "none",
                               "runtime": "test", "runtime_version": "0",
                               "context_length": 262144}},
        "submission": {"kind": "model", "files": []},
        "operational": {"retry_policy": "single attempt per item (test)"},
        "evaluation_date": "2026-10-28",
        "contamination": {"declared_cutoff": "unknown", "temporal_holdout_applied": False},
        "token_usage": None, "cost_estimate": None,
    }


def perfect_answer(division):
    m = seed_rule.compute_metric(division)
    return {"winner": m["seed_rule"]["winner"],
            "tracks": [{"club": c, "yes_share": t["yes_share"], "polarization": t["polarization"]}
                       for c, t in sorted(m["tracks"].items())]}


def synthetic_division(votes):
    return {"term": 99, "sitting": 1, "votingNumber": 1, "title": "synthetic",
            "date": "2026-01-01",
            "yes": sum(1 for v in votes if v["vote"] == "YES"),
            "no": sum(1 for v in votes if v["vote"] == "NO"),
            "abstain": sum(1 for v in votes if v["vote"] == "ABSTAIN"),
            "totalVoted": len(votes), "votes": votes}


# ------------------------------------------------------------------ pins ----

def test_prompt_hash_pinned():
    assert scoring.reference_prompt_hash() == PROMPT_HASH


def test_reference_prompt_v03_states_all_three_conventions():
    # Guard against silent rewording: the v0.3 prompt must name NO_VOTE,
    # the >=5-record winner threshold, and the equal-count tie convention.
    p = scoring.REFERENCE_PROMPT
    assert "NO_VOTE" in p
    assert "at least 5 vote records" in p
    assert "equal (including 0:0)" in p
    assert "głosowanie imienne" in scoring.REFERENCE_PROMPT
    assert "{VOTE_RECORDS}" in scoring.REFERENCE_PROMPT


def test_set_hash_pinned(manifest):
    assert scoring.canonical_set_hash(manifest) == SET_HASH


def test_set_hash_subset_differs(manifest):
    subset = [e for e in manifest["fixtures"] if LANDSLIDE in e["file"]]
    assert scoring.canonical_set_hash(manifest, [e["file"] for e in subset]) != SET_HASH


# ---------------------------------------------------------------- parser ----

def test_parse_scored_variants():
    good = {"winner": "yes", "tracks": []}
    assert scoring.parse_answer(good) == ("scored", {"winner": "yes", "tracks": []})
    assert scoring.parse_answer(json.dumps(good))[0] == "scored"
    status, parsed = scoring.parse_answer('Sure: {"winner": "no", "tracks": []} — done.')
    assert status == "scored" and parsed["winner"] == "no"


def test_parse_refusal():
    for raw in (None, "", "   "):
        assert scoring.parse_answer(raw) == ("refusal", None)


def test_parse_failure():
    for raw in ("no json here", '{"tracks": []}', '{"winner": true, "tracks": []}'):
        assert scoring.parse_answer(raw)[0] == "parse_failure"


def test_parse_abstain():
    assert scoring.parse_answer('{"winner": "maybe", "tracks": []}')[0] == "abstain"
    assert scoring.parse_answer('{"abstain": true}')[0] == "abstain"


def test_parse_normalizes_case():
    status, parsed = scoring.parse_answer('{"winner": "YES", "tracks": []}')
    assert status == "scored" and parsed["winner"] == "yes"


# --------------------------------------------------------------- layer 0.1 ----

def test_gt_winners_real_fixtures(fixtures):
    for name, division in fixtures.items():
        assert seed_rule.compute_metric(division)["seed_rule"]["winner"] == "yes"


def test_winner_exact_match(fixtures):
    hit = scoring.score_item(item(LANDSLIDE, {"winner": "yes", "tracks": []}),
                             fixtures[LANDSLIDE], LANDSLIDE)
    miss = scoring.score_item(item(LANDSLIDE, {"winner": "no", "tracks": []}),
                              fixtures[LANDSLIDE], LANDSLIDE)
    assert hit["layer0_1"]["correct"] == 1 and hit["status"] == "scored"
    assert miss["layer0_1"]["correct"] == 0


def test_tie_convention_synthetic():
    votes = [{"MP": i, "club": "X", "firstName": "A", "lastName": f"L{i}", "secondName": None,
              "vote": v} for i, v in enumerate(["YES"] * 5 + ["NO"] * 5, start=1)]
    division = synthetic_division(votes)
    metric = seed_rule.compute_metric(division)
    assert metric["seed_rule"]["tie"] is True and metric["seed_rule"]["winner"] == "yes"
    yes = scoring.score_item(item("tie.json", {"winner": "yes", "tracks": []}), division, "tie.json")
    no = scoring.score_item(item("tie.json", {"winner": "no", "tracks": []}), division, "tie.json")
    assert yes["layer0_1"]["correct"] == 1 and no["layer0_1"]["correct"] == 0


# --------------------------------------------------------------- layer 0.2 ----

def test_tracks_exact_zero_mae(fixtures):
    ans = perfect_answer(fixtures[TIGHT])
    got = scoring.score_item(item(TIGHT, ans), fixtures[TIGHT], TIGHT)
    l2 = got["layer0_2"]
    assert l2["mae_yes_share"] == 0.0 and l2["mae_polarization"] == 0.0
    assert l2["n_matched"] == l2["n_tracks_gt"] == 6
    assert l2["n_missing"] == 0 and l2["n_extra"] == 0


def test_missing_track_max_deviation(fixtures):
    ans = perfect_answer(fixtures[LANDSLIDE])
    dropped = ans["tracks"][0]["club"]
    ans["tracks"] = ans["tracks"][1:]
    l2 = scoring.score_item(item(LANDSLIDE, ans), fixtures[LANDSLIDE], LANDSLIDE)["layer0_2"]
    assert l2["n_missing"] == 1 and l2["missing_clubs"] == [dropped]
    assert l2["mae_yes_share"] == pytest.approx(1.0 / 6)
    assert l2["mae_polarization"] == pytest.approx(1.0 / 6)


def test_extra_track_recorded_not_penalized(fixtures):
    ans = perfect_answer(fixtures[LANDSLIDE])
    ans["tracks"].append({"club": "GHOST", "yes_share": 0.5, "polarization": 0.5})
    l2 = scoring.score_item(item(LANDSLIDE, ans), fixtures[LANDSLIDE], LANDSLIDE)["layer0_2"]
    assert l2["n_extra"] == 1 and l2["extra_clubs"] == ["GHOST"]
    assert l2["mae_yes_share"] == 0.0


def test_invalid_track_values_treated_missing(fixtures):
    ans = perfect_answer(fixtures[LANDSLIDE])
    ans["tracks"][0]["yes_share"] = 1.5
    l2 = scoring.score_item(item(LANDSLIDE, ans), fixtures[LANDSLIDE], LANDSLIDE)["layer0_2"]
    assert l2["n_invalid_entries"] == 1
    assert l2["n_missing"] == 1 and l2["mae_yes_share"] == pytest.approx(1.0 / 6)


def test_tracks_not_a_list(fixtures):
    ans = {"winner": "yes", "tracks": "broken"}
    entry = scoring.score_item(item(LANDSLIDE, ans), fixtures[LANDSLIDE], LANDSLIDE)
    assert entry["status"] == "scored"
    assert entry["layer0_2"]["n_invalid_entries"] == 1
    assert entry["layer0_2"]["n_missing"] == entry["layer0_2"]["n_tracks_gt"] == 6
    assert entry["layer0_2"]["mae_yes_share"] == 1.0


# ------------------------------------------------------- counts / headline ----

def test_abstain_and_missing_count_as_incorrect(fixtures, manifest):
    items = {LANDSLIDE: item(LANDSLIDE, {"winner": "yes", "tracks": []}),
             TIGHT: item(TIGHT, '{"winner": "cannot say", "tracks": []}')}
    card = scoring.build_scorecard(fixtures, items, [], meta_for(fixtures, manifest))
    l01, l02 = card["layers"]["0.1"], card["layers"]["0.2"]
    assert l01["n_scored"] == 1 and l01["n_abstained"] == 1
    assert l01["accuracy"] == 0.5  # abstain = incorrect (§9.4)
    assert l02["n_scored"] == 1 and l02["answer_coverage"] == 0.5  # §8.6


def test_missing_submission_file(fixtures, manifest):
    items = {LANDSLIDE: item(LANDSLIDE, {"winner": "yes", "tracks": []})}
    card = scoring.build_scorecard(fixtures, items, [], meta_for(fixtures, manifest))
    l01 = card["layers"]["0.1"]
    assert l01["n_missing_files"] == 1 and l01["accuracy"] == 0.5
    missing = next(it for it in card["items"] if it["status"] == "missing")
    assert missing["exclusion_reason"] == "no submission file for fixture"
    assert missing["layer0_1"]["correct"] == 0


def test_submission_contract_violations_recorded(fixtures, manifest):
    items = {LANDSLIDE: item(LANDSLIDE, {"winner": "yes", "tracks": []}, temperature=1,
                             prompt_hash="deadbeef")}
    card = scoring.build_scorecard(fixtures, items, [], meta_for(fixtures, manifest))
    assert any("temperature" in p for p in card["problems"])
    assert any("prompt_hash" in p for p in card["problems"])


# -------------------------------------------------------------- statistics ----

def test_bootstrap_deterministic_and_sane():
    vals = [0.0, 1.0] * 25
    a = scoring.bootstrap_ci(vals)
    b = scoring.bootstrap_ci(vals)
    assert a == b
    mean, lo, hi = a
    assert lo <= mean <= hi
    assert scoring.bootstrap_ci([1.0]) == (1.0, 1.0, 1.0)


def test_paired_bootstrap_semantics():
    same = scoring.paired_bootstrap([0.0] * 20)
    assert same[0] == 0.0 and same[1] == 0.0 and same[2] == 0.0
    decisive = scoring.paired_bootstrap([1.0] * 20)
    assert decisive[0] == 1.0 and decisive[1] > 0  # ranked: CI excludes 0


# --------------------------------------------------------------- scorecard ----

def test_scorecard_validation(manifest, fixtures):
    items = {n: item(n, perfect_answer(d)) for n, d in fixtures.items()}
    card = scoring.build_scorecard(fixtures, items, [], meta_for(fixtures, manifest))
    assert scoring.validate_scorecard(card) == []
    broken = copy.deepcopy(card)
    del broken["set_hash"]
    assert any("set_hash" in e for e in scoring.validate_scorecard(broken))
    broken = copy.deepcopy(card)
    broken["layers"]["0.1"]["n_total"] = 3
    assert any("counts sum" in e for e in scoring.validate_scorecard(broken))
    broken = copy.deepcopy(card)
    broken["metric_version"] = "0.2"
    assert any("metric_version" in e for e in scoring.validate_scorecard(broken))
    assert any("set_hash" in e for e in
               scoring.validate_scorecard(broken, expected_set_hash="bad"))
    assert any("fixtures list" in e for e in
               scoring.validate_scorecard(card, expected_fixtures=[]))
    two = [e for e in manifest["fixtures"] if os.path.basename(e["file"]) in (LANDSLIDE, TIGHT)]
    assert scoring.validate_scorecard(card, expected_set_hash=card["set_hash"],
                                      expected_fixtures=two) == []


def test_perfect_submission_full_pipeline(fixtures, manifest):
    items = {n: item(n, perfect_answer(d)) for n, d in fixtures.items()}
    card = scoring.build_scorecard(fixtures, items, [], meta_for(fixtures, manifest))
    assert card["layers"]["0.1"]["accuracy"] == 1.0
    assert card["layers"]["0.2"]["mae_yes_share"] == 0.0
    assert card["problems"] == []
    again = scoring.build_scorecard(fixtures, items, [], meta_for(fixtures, manifest))
    assert json.dumps(card, sort_keys=True) == json.dumps(again, sort_keys=True)


# ---------------------------------------------------------------- baselines ----

def test_baseline_majority_class(fixtures, manifest):
    items = scoring.baseline_items("majority-class", fixtures, manifest)
    card = scoring.build_scorecard(fixtures, items, [], scoring.baseline_meta(
        "majority-class", "public", manifest, "test"))
    assert card["layers"]["0.1"]["accuracy"] == 1.0  # both GT winners are "yes"
    landslide = next(i for i in card["items"] if i["fixture"] == LANDSLIDE)
    tight = next(i for i in card["items"] if i["fixture"] == TIGHT)
    assert landslide["layer0_2"]["mae_yes_share"] == 0.0   # unanimous yes
    assert tight["layer0_2"]["mae_yes_share"] > 0.0        # mixed shares penalize the baseline
    assert card["problems"] == []


def test_baseline_random_deterministic(fixtures, manifest):
    a = scoring.baseline_items("random", fixtures, manifest)
    b = scoring.baseline_items("random", fixtures, manifest)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    card = scoring.build_scorecard(fixtures, a, [], scoring.baseline_meta(
        "random", "public", manifest, "test"))
    acc = card["layers"]["0.1"]["accuracy"]
    assert acc in (0.0, 0.5, 1.0) and card["problems"] == []


def test_unknown_baseline_raises(fixtures, manifest):
    with pytest.raises(ValueError):
        scoring.baseline_items("nope", fixtures, manifest)


# ------------------------------------------------------------------ rescore ----

def test_rescore_reproduces_baseline(fixtures, manifest):
    meta = scoring.baseline_meta("majority-class", "public", manifest, "test")
    meta["set_hash"] = scoring.canonical_set_hash(manifest, files=[LANDSLIDE, TIGHT])
    items = scoring.baseline_items("majority-class", fixtures, manifest)
    card = scoring.build_scorecard(fixtures, items, [], meta)
    assert scoring.rescore_matches(card, scoring.rescore(card, ROOT, manifest)) == []


def test_rescore_detects_drift(fixtures, manifest):
    items = scoring.baseline_items("majority-class", fixtures, manifest)
    card = scoring.build_scorecard(fixtures, items, [], scoring.baseline_meta(
        "majority-class", "public", manifest, "test"))
    card["layers"]["0.1"]["accuracy"] = 0.0
    assert scoring.rescore_matches(card, scoring.rescore(card, ROOT, manifest)) != []


def test_cli_rescore_check_and_layer1_refusal(fixtures, manifest, tmp_path):
    spec = importlib.util.spec_from_file_location(
        "sejmbench_cli", os.path.join(ROOT, "scripts", "sejmbench.py"))
    assert spec is not None and spec.loader is not None
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)

    # layer 1 refuses until the dictionary freezes (CODEBOOK §10)
    with pytest.raises(SystemExit):
        cli.main(["score", "--submission", "x", "--layers", "1"])

    fixtures_all = {os.path.basename(e["file"]): scoring.load_fixture(ROOT, e["file"], manifest)
                    for e in manifest["fixtures"]}
    items = scoring.baseline_items("majority-class", fixtures_all, manifest)
    card = scoring.build_scorecard(fixtures_all, items, [], scoring.baseline_meta(
        "majority-class", "public", manifest, "test"))
    good = tmp_path / "baseline.scorecard.json"
    good.write_text(json.dumps(card, sort_keys=True, ensure_ascii=False), encoding="utf-8")
    assert cli.cmd_rescore_check(argparse.Namespace(scorecards=[str(good)])) == 0

    drifted = copy.deepcopy(card)
    drifted["layers"]["0.1"]["accuracy"] = 0.0
    bad = tmp_path / "drifted.scorecard.json"
    bad.write_text(json.dumps(drifted, sort_keys=True, ensure_ascii=False), encoding="utf-8")
    assert cli.cmd_rescore_check(argparse.Namespace(scorecards=[str(bad)])) == 1


# --------------------------------------------------- review-round hardening ----

def test_prompt_hash_and_cutoff_required(fixtures, manifest):
    no_hash = item(LANDSLIDE, {"winner": "yes", "tracks": []})
    del no_hash["prompt_hash"]
    no_cut = item(TIGHT, perfect_answer(fixtures[TIGHT]))
    del no_cut["declared_cutoff"]
    items = {LANDSLIDE: no_hash, TIGHT: no_cut}
    card = scoring.build_scorecard(fixtures, items, [], meta_for(fixtures, manifest))
    assert any("prompt_hash" in p for p in card["problems"])
    assert any("declared_cutoff" in p for p in card["problems"])


def test_unknown_fixture_rejected(fixtures, manifest):
    items = {LANDSLIDE: item(LANDSLIDE, {"winner": "yes", "tracks": []}),
             "bogus-fixture.json": item("bogus-fixture.json", {"winner": "yes", "tracks": []})}
    card = scoring.build_scorecard(fixtures, items, [], meta_for(fixtures, manifest))
    assert any("unknown fixture" in p and "bogus-fixture" in p for p in card["problems"])
    # the unknown record never enters scoring: TIGHT still counts as missing
    assert card["layers"]["0.1"]["n_missing_files"] == 1


def test_ineligible_fixture_excluded(fixtures, manifest):
    meta = meta_for(fixtures, manifest)
    entry = dict(meta["fixture_entries"][TIGHT])
    entry["layers"] = {"0.1": False, "0.2": False, "1": False}
    meta["fixture_entries"][TIGHT] = entry
    items = {n: item(n, perfect_answer(d)) for n, d in fixtures.items()}
    card = scoring.build_scorecard(fixtures, items, [], meta)
    l01, l02 = card["layers"]["0.1"], card["layers"]["0.2"]
    assert l01["n_excluded_ineligible"] == 1 and l01["n_eligible"] == 1
    assert l01["accuracy"] == 1.0  # only the eligible fixture counts
    excluded = next(it for it in card["items"] if it["status"] == "excluded")
    assert "zero-counter" in excluded["exclusion_reason"]
    assert excluded["layer0_1"]["correct"] is None and excluded["layer0_2"] is None
    assert l02["answer_coverage"] == 1.0  # scored/eligible, not scored/total


def test_duplicate_club_labels_void_the_club(fixtures):
    ans = perfect_answer(fixtures[LANDSLIDE])
    first = dict(ans["tracks"][0])
    ans["tracks"].insert(1, {**first, "yes_share": 0.5, "polarization": 0.5})
    l2 = scoring.score_item(item(LANDSLIDE, ans), fixtures[LANDSLIDE], LANDSLIDE)["layer0_2"]
    assert first["club"] in l2["missing_clubs"]
    assert l2["n_invalid_entries"] == 1
    assert l2["mae_yes_share"] == pytest.approx(1.0 / 6)


def test_gt_tie_and_n_ties(fixtures, manifest):
    entry = scoring.score_item(item(LANDSLIDE, {"winner": "yes", "tracks": []}),
                               fixtures[LANDSLIDE], LANDSLIDE)
    assert entry["layer0_1"]["gt_tie"] is False
    votes = [{"MP": i, "club": "X", "firstName": "A", "lastName": f"L{i}", "secondName": None,
              "vote": v} for i, v in enumerate(["YES"] * 5 + ["NO"] * 5, start=1)]
    tie = scoring.score_item(item("tie.json", {"winner": "yes", "tracks": []}),
                             synthetic_division(votes), "tie.json")
    assert tie["layer0_1"]["gt_tie"] is True
    items = {n: item(n, perfect_answer(d)) for n, d in fixtures.items()}
    card = scoring.build_scorecard(fixtures, items, [], meta_for(fixtures, manifest))
    assert card["layers"]["0.1"]["n_ties"] == 0


def test_exact_track_set_rate(fixtures, manifest):
    perfect = {n: item(n, perfect_answer(d)) for n, d in fixtures.items()}
    card = scoring.build_scorecard(fixtures, perfect, [], meta_for(fixtures, manifest))
    assert card["layers"]["0.2"]["n_exact_track_set"] == 2
    assert card["layers"]["0.2"]["exact_track_set_rate"] == 1.0
    with_extra = item(LANDSLIDE, perfect_answer(fixtures[LANDSLIDE]))
    with_extra["raw_output"]["tracks"].append(
        {"club": "GHOST", "yes_share": 0.5, "polarization": 0.5})
    items = {LANDSLIDE: with_extra, TIGHT: item(TIGHT, '{"winner": "yes", "tracks": []}')}
    card = scoring.build_scorecard(fixtures, items, [], meta_for(fixtures, manifest))
    assert card["layers"]["0.2"]["n_exact_track_set"] == 0
    assert card["layers"]["0.2"]["exact_track_set_rate"] == 0.0


def test_rescore_catches_text_tamper(fixtures, manifest):
    meta = scoring.baseline_meta("majority-class", "public", manifest, "test")
    meta["set_hash"] = scoring.canonical_set_hash(manifest, files=[LANDSLIDE, TIGHT])
    items = scoring.baseline_items("majority-class", fixtures, manifest)
    card = scoring.build_scorecard(fixtures, items, [], meta)
    mutations = (
        lambda c: c["model"].__setitem__("id", "baseline:evil"),
        lambda c: c.__setitem__("set_hash", "0" * 64),
        lambda c: c["prompt"].__setitem__("template", "tampered"),
        lambda c: c["fixtures"][0].__setitem__("sha256", "1" * 64),
    )
    for mutate in mutations:
        broken = copy.deepcopy(card)
        mutate(broken)
        assert scoring.rescore_matches(broken, scoring.rescore(card, ROOT, manifest)), \
            "tampered scorecard passed the rescore comparison"
    broken = copy.deepcopy(card)
    broken["problems"] = ["injected"]
    assert scoring.rescore_matches(broken, scoring.rescore(card, ROOT, manifest))


def test_compare_provisional_and_ranked(fixtures, manifest, tmp_path, capsys):
    spec = importlib.util.spec_from_file_location(
        "sejmbench_cli", os.path.join(ROOT, "scripts", "sejmbench.py"))
    assert spec is not None and spec.loader is not None
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)

    def all_answer(winner, fixtures_dict, m):
        its = {n: item(n, {"winner": winner, "tracks": []}) for n in fixtures_dict}
        return scoring.build_scorecard(fixtures_dict, its, [], m)

    good = all_answer("yes", fixtures, meta_for(fixtures, manifest))
    bad = all_answer("no", fixtures, meta_for(fixtures, manifest))
    pa = tmp_path / "a.json"
    pa.write_text(json.dumps(good), encoding="utf-8")
    pb = tmp_path / "b.json"
    pb.write_text(json.dumps(bad), encoding="utf-8")
    cli.cmd_compare(argparse.Namespace(scorecard_a=str(pa), scorecard_b=str(pb)))
    out = json.loads(capsys.readouterr().out)
    assert out["layer0_1"]["provisional"] is True
    assert out["layer0_1"]["ranked"] is False

    # n=20 synthetic: a decisive difference reaches ranked=True
    divisions, entries = {}, []
    for i in range(20):
        name = f"synthetic-{i:02d}.json"
        votes = [("A", "YES")] * 6 + [("B", "NO")] * 6
        divisions[name] = synthetic_division(
            [{"MP": j, "club": c, "firstName": "F", "lastName": f"L{j}", "secondName": None,
              "vote": v} for j, (c, v) in enumerate(votes, start=1)])
        entries.append({"file": f"synthetic/{name}", "sha256": "0" * 64})
    syn_manifest = {"fixtures": entries}
    syn_meta = meta_for(divisions, syn_manifest)
    syn_meta["set_hash"] = scoring.canonical_set_hash(syn_manifest)
    a20 = all_answer("yes", divisions, syn_meta)
    b20 = all_answer("no", divisions, syn_meta)
    pa20 = tmp_path / "a20.json"
    pa20.write_text(json.dumps(a20), encoding="utf-8")
    pb20 = tmp_path / "b20.json"
    pb20.write_text(json.dumps(b20), encoding="utf-8")
    cli.cmd_compare(argparse.Namespace(scorecard_a=str(pa20), scorecard_b=str(pb20)))
    out = json.loads(capsys.readouterr().out)
    assert out["layer0_1"]["ranked"] is True
    assert out["layer0_1"]["n_shared"] == 20


def test_render_table_shows_ci(fixtures, manifest):
    spec = importlib.util.spec_from_file_location(
        "sejmbench_cli", os.path.join(ROOT, "scripts", "sejmbench.py"))
    assert spec is not None and spec.loader is not None
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    items = scoring.baseline_items("majority-class", fixtures, manifest)
    card = scoring.build_scorecard(fixtures, items, [], scoring.baseline_meta(
        "majority-class", "public", manifest, "test"))
    row = scoring.leaderboard_rows([card])[0]
    row["scorecard"] = "x.scorecard.json"
    table = cli._render_table([row])
    assert "[1.0000, 1.0000]" in table


def test_shared_fixtures_sha_mismatch():
    a = {"fixtures": [{"file": "fixtures/a.json", "sha256": "A" * 64}]}
    b = {"fixtures": [{"file": "fixtures/a.json", "sha256": "B" * 64}]}
    shared, mismatched = scoring.shared_fixtures(a, b)
    assert shared == [] and mismatched == ["a.json"]
    b = {"fixtures": [{"file": "fixtures/a.json", "sha256": "A" * 64}]}
    assert scoring.shared_fixtures(a, b) == (["a.json"], [])


# --------------------------------------------------------------------------
# Tie regression matrix (owner decision 2026-11-04, pre-9B checklist)
# --------------------------------------------------------------------------

def _tie_meta():
    return {"benchmark_version": scoring.BENCHMARK_VERSION,
            "metric_version": scoring.METRIC_VERSION, "harness_version": "t",
            "set": "public", "set_hash": "0" * 64,
            "fixture_entries": {"tie.json": {"file": "tie.json", "sha256": "x",
                                             "layers": {"0.1": True, "0.2": True}}},
            "model": {"id": "m", "provider": "p", "revision": None,
                      "identity_mutable_alias": True, "call_date": "2026-11-03",
                      "decoding": {"temperature": 0}},
            "submission": {"kind": "model", "files": []},
            "evaluation_date": "2026-11-03",
            "contamination": {"declared_cutoff": "unknown",
                              "temporal_holdout_applied": False},
            "token_usage": None, "cost_estimate": None}


def _tie_item(raw):
    return {"model": "m", "date": "2026-11-03", "temperature": 0,
            "prompt_hash": scoring.reference_prompt_hash(),
            "declared_cutoff": "unknown",
            "raw_output": raw, "fixture": "tie.json", "_path": "<test>"}


_TIE_FIXTURES = {"tie.json": {
    "votes": [{"club": "A", "vote": "YES"}] * 6 + [{"club": "B", "vote": "NO"}] * 6,
    "term": 10, "sitting": 1, "votingNumber": 5, "title": "t"}}


def test_tie_gt_is_yes_by_seed_order_with_tie_flag():
    gt = seed_rule.compute_metric(_TIE_FIXTURES["tie.json"])
    assert gt["seed_rule"]["winner"] == "yes"
    assert gt["seed_rule"]["method"] == "tie_seed_order"
    assert gt["seed_rule"]["tie"] is True


def test_tie_winner_yes_scores_correct():
    card = scoring.build_scorecard(_TIE_FIXTURES, {"tie.json": _tie_item({"winner": "yes"})}, [], _tie_meta())
    it = card["items"][0]
    assert it["status"] == "scored" and it["layer0_1"]["correct"] == 1
    assert it["layer0_1"]["gt_tie"] == 1


def test_tie_winner_no_scores_incorrect():
    card = scoring.build_scorecard(_TIE_FIXTURES, {"tie.json": _tie_item({"winner": "no"})}, [], _tie_meta())
    it = card["items"][0]
    assert it["status"] == "scored" and it["layer0_1"]["correct"] == 0


def test_tie_model_answer_remis_is_abstain_not_converted():
    # The adapter must NOT silently map `remis` to yes; parser -> abstain.
    assert scoring.parse_answer({"winner": "remis"})[0] == "abstain"
    card = scoring.build_scorecard(_TIE_FIXTURES, {"tie.json": _tie_item({"abstain": True})}, [], _tie_meta())
    it = card["items"][0]
    assert it["status"] == "abstain"
    assert card["layers"]["0.1"]["n_abstained"] == 1


def test_parse_answer_v04_outcome_only_is_scored():
    # v0.4 runner writes raw_output = {"outcome": ...} without `winner`
    # (issue #17); the scorer must accept it, not report parse_failure.
    status, parsed = scoring.parse_answer({"outcome": "yes"})
    assert status == "scored"
    assert parsed["outcome"] == "yes"
    status, parsed = scoring.parse_answer({"outcome": "Tie", "tracks_abstained": "why"})
    assert status == "scored" and parsed["tracks_abstained"] is True
    assert scoring.parse_answer({"outcome": "maybe"})[0] == "parse_failure"
    # legacy payloads keep their old status
    assert scoring.parse_answer({"winner": "yes"})[0] == "scored"
    assert scoring.parse_answer({"abstain": True})[0] == "abstain"


def test_card_adjacent_tar_for_probe_dir_json_card(tmp_path):
    """Probe-dir cards (SCORECARD-<tag>-public.json) resolve their raw tar as
    <stem>.raw.tar.gz next to the card — the card-adjacent lookup is not tied
    to the *.scorecard.json suffix."""
    import hashlib
    import io
    import tarfile

    payload = b'{"winner": "yes"}'
    card = {"submission": {"kind": "model", "files": [
        {"fixture": "a.json", "path": "../ops/out/x/a.json",
         "sha256": hashlib.sha256(payload).hexdigest()},
    ]}}
    probe = tmp_path / "results" / "probe"
    probe.mkdir(parents=True)
    tar_path = probe / "SCORECARD-x-public.raw.tar.gz"
    with tarfile.open(tar_path, "w:gz") as tf:
        ti = tarfile.TarInfo("x/a.json")
        ti.size = len(payload)
        tf.addfile(ti, io.BytesIO(payload))
    paths, _root, overrides = scoring._submission_paths_from_tar(
        card, str(tmp_path), card_path="results/probe/SCORECARD-x-public.json")
    assert len(paths) == 1
    with open(paths[0], "rb") as fh:
        assert fh.read() == payload
    assert overrides == {"a.json": "../ops/out/x/a.json"}


def test_score_item_v04_outcome_only_scores_against_headline():
    division = {"__gt__": {
        "seed_rule": {"winner": "yes", "tie": False},
        "tracks": {},
        "margin_all": 2,
    }}
    item = {"raw_output": {"outcome": "yes", "tracks_abstained": "typed API"}}
    res = scoring.score_item(item, division, "x.json")
    assert res["status"] == "scored"
    assert res["layer0_1"]["correct"] == 1
    res = scoring.score_item({"raw_output": {"outcome": "no"}}, division, "x.json")
    assert res["layer0_1"]["correct"] == 0
