"""Tests for the #22 AC4 metrics script (scripts/cf_metrics_v2.py).

Covers issue #22 acceptance criterion AC4: the three metric families
reported SEPARATELY (never aggregated into one number) — perturbed-GT
accuracy, balanced accuracy + per-class recalls, constant-answer
baselines, flip responsiveness with the Lean counter set (strict /
stuck / sticky / incidental / wrong_wrong, FlipPair.lean), the mandatory
4-way contingency with explicit denominators, per-class/per-band/per-cell
breakdowns, the sitting-distribution dependency statement, and the
optional repeated-original control arm with the FULL response
distribution (refinement 4).

The fixture is a hand-computed 8-item pool: 4 yes2no + 4 no2yes (pool
balanced 4/4, leakage ceiling 0.500 < 0.55), one coverage gap, answers
covering every responsiveness category, tie and abstain answers, and a
covered set that is deliberately UNBALANCED (3 yes / 4 no) so the tests
pin that acc != BA when coverage breaks the balance (the Lean #27
`acc_eq_BA_under_balance` premise is balance of the EVALUATED set).
"""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
METRICS = os.path.join(ROOT, "scripts", "cf_metrics_v2.py")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, ROOT)
import cf_metrics_v2 as cm  # noqa: E402

# (item_id, gt_orig, margin, gt_pert, direction, band, orig_choice, pert_choice)
# pert_choice None => item missing from the perturbed arm (coverage gap).
SPEC = [
    ("term10-s1-v1", "yes", 3,   "no",  "yes2no", "narrow", "za",                 "przeciw"),
    ("term10-s1-v2", "yes", 20,  "no",  "yes2no", "close",  "za",                 "za"),
    ("term10-s1-v3", "yes", 100, "no",  "yes2no", "wide",   "za",                 "remis"),
    ("term10-s2-v4", "no",  -4,  "yes", "no2yes", "narrow", "za",                 "za"),
    ("term10-s2-v5", "no",  -30, "yes", "no2yes", "close",  "za",                 "przeciw"),
    ("term10-s2-v6", "no",  -80, "yes", "no2yes", "wide",   "za",                 None),
    ("term10-s2-v7", "no",  -2,  "yes", "no2yes", "narrow", "nie_do_okreslenia",  "za"),
    ("term10-s1-v8", "yes", 10,  "no",  "yes2no", "close",  "remis",              "remis"),
]

# Hand-computed expectations for SPEC (see module docstring):
#   covered 7/8; pert-correct: v1, v4, v7 -> accuracy 3/7
#   recall_yes 2/3 (v4, v7; v5 wrong), recall_no 1/4 (v1; v2, v3, v8 wrong)
#   BA = (2/3 + 1/4)/2 = 11/24; covered set UNBALANCED (3 yes / 4 no)
#   pool baselines: always-za 4/8, always-no 4/8 (ceiling 0.500, gate PASS)
#   responsiveness: strict 1 (v1), stuck 2 (v2 sticky, v3), incidental 2
#   (v4, v7), wrong_wrong 2 (v5, v8), coverage_gap 1 (v6); changed 4/7
EXP = {
    "n_pool": 8, "n_covered": 7,
    "accuracy": (3, 7),
    "recall_yes": (2, 3), "recall_no": (1, 4),
    "ba": 11 / 24,
    "baseline_za_pool": (4, 8), "baseline_no_pool": (4, 8),
    "strict": 1, "stuck": 2, "sticky": 1, "incidental": 2,
    "wrong_wrong": 2, "coverage_gap": 1, "changed": 4, "n_orig_correct": 3,
}


def _manifest_item(iid, gt_o, margin, gt_p, direction, band):
    return {
        "item_id": iid, "perturbation": "flip",
        "gt_original": {"winner": gt_o, "tie": False, "method": "majority",
                        "seed_margin": margin},
        "gt_perturbed": {"winner": gt_p, "tie": False, "method": "majority",
                         "seed_margin": -margin if abs(margin) > 1 else 2},
        "direction": direction, "band": band,
        "cell": f"{direction}/{band}",
    }


def _write_fixture(tmp_path, spec=SPEC, balance=None):
    """Manifest + original arm + perturbed arm dirs; returns (paths, manifest)."""
    base = tmp_path / "dump"
    base.mkdir(exist_ok=True)
    items = [_manifest_item(*row[:6]) for row in spec]
    if balance is None:
        balance = {}
        for it in items:
            balance[it["gt_perturbed"]["winner"]] = \
                balance.get(it["gt_perturbed"]["winner"], 0) + 1
    manifest = {"kind": "sejmbench-counterfactual-v2", "issue": 22,
                "items": items, "perturbed_gt_balance": balance}
    mpath = base / "manifest-cf-v2.json"
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False)

    orig_dir = base / "orig"
    run_dir = base / "run"
    orig_dir.mkdir(exist_ok=True)
    run_dir.mkdir(exist_ok=True)
    for iid, _go, _m, _gp, _d, _b, oc, pc in spec:
        with open(orig_dir / f"{iid}.json", "w", encoding="utf-8") as fh:
            json.dump({"raw_output": {"choice": oc}}, fh)
        if pc is not None:
            with open(run_dir / f"{iid}.json", "w", encoding="utf-8") as fh:
                json.dump({"raw_output": {"choice": pc}}, fh)
    return str(mpath), str(orig_dir), str(run_dir), manifest


def _run(args, timeout=120):
    env = dict(os.environ)
    return subprocess.run([sys.executable, METRICS] + args,
                          capture_output=True, text=True, env=env,
                          timeout=timeout)


@pytest.fixture(scope="module")
def fixture(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("cfmetrics")
    mpath, orig, run, manifest = _write_fixture(tmp)
    r = _run([mpath, "--run", run, "--original-dir", orig,
              "--model-id", "test-model"])
    assert r.returncode == 0, r.stderr
    out = tmp / "dump"
    verdicts = [json.loads(l) for l in
                open(out / "cf-metrics-v2-verdicts.jsonl", encoding="utf-8")]
    report = open(out / "cf-metrics-v2-report.md", encoding="utf-8").read()
    return {"manifest": mpath, "orig": orig, "run": run, "tmp": tmp,
            "verdicts": verdicts, "report": report, "run_result": r}


# --- unit: Wilson CI -------------------------------------------------------

def test_wilson_known_values():
    lo, hi = cm.wilson_ci(60, 120)
    assert abs(lo - 0.411939) < 1e-5 and abs(hi - 0.588061) < 1e-5
    lo, hi = cm.wilson_ci(30, 60)
    assert abs(lo - 0.377350) < 1e-5 and abs(hi - 0.622650) < 1e-5
    lo, hi = cm.wilson_ci(0, 10)
    assert lo == 0.0
    lo, hi = cm.wilson_ci(10, 10)
    assert hi == 1.0
    assert cm.wilson_ci(5, 0) is None


def test_wilson_narrower_with_larger_n():
    lo1, hi1 = cm.wilson_ci(30, 60)
    lo2, hi2 = cm.wilson_ci(60, 120)
    assert (hi2 - lo2) < (hi1 - lo1)


# --- unit: helpers ----------------------------------------------------------

def test_parse_item_id():
    assert cm.parse_item_id("term10-s3-v42") == {
        "term": 10, "sitting": 3, "voting": 42}
    assert cm.parse_item_id("garbage") is None
    assert cm.parse_item_id("") is None
    assert cm.parse_item_id(None) is None


def test_answer_bucket():
    assert cm.answer_bucket(False, None) == "missing"
    assert cm.answer_bucket(True, "za") == "yes"
    assert cm.answer_bucket(True, "przeciw") == "no"
    assert cm.answer_bucket(True, "remis") == "tie"
    assert cm.answer_bucket(True, "nie_do_okreslenia") == "abstain"
    assert cm.answer_bucket(True, "bogus") == "other"


def test_responsiveness_categories():
    assert cm.responsiveness_category(True, True, False) == ("strict", False)
    assert cm.responsiveness_category(True, True, True) == ("strict", False)
    assert cm.responsiveness_category(True, False, True) == ("stuck", True)
    assert cm.responsiveness_category(True, False, False) == ("stuck", False)
    assert cm.responsiveness_category(False, True, True) == ("incidental", False)
    assert cm.responsiveness_category(False, True, False) == ("incidental", False)
    assert cm.responsiveness_category(False, False, True) == ("wrong_wrong", False)
    assert cm.responsiveness_category(False, False, False) == ("wrong_wrong", False)


def _verdict(gt_p, m_pert, m_orig, cat, sticky=False, changed=True,
             direction="yes2no", band="narrow", sitting=1):
    return {"item_id": f"term10-s{sitting}-v1", "arm": "flip",
            "direction": direction, "band": band,
            "cell": f"{direction}/{band}", "sitting": sitting,
            "gt_original": "yes" if gt_p == "no" else "no",
            "gt_perturbed": gt_p,
            "answer_original_run": "yes", "answer_perturbed_run": "no",
            "matches_original_gt": m_orig, "matches_perturbed_gt": m_pert,
            "changed_answer_vs_original_run": changed,
            "responsiveness_category": cat, "sticky": sticky}


def test_acc_eq_ba_when_covered_set_balanced():
    # Lean #27 premise: balance of the EVALUATED set => acc == BA
    vs = [_verdict("no", True, True, "strict", changed=True),
          _verdict("no", True, True, "strict", changed=True),
          _verdict("yes", True, True, "strict", changed=True,
                   direction="no2yes"),
          _verdict("yes", True, True, "strict", changed=True,
                   direction="no2yes")]
    m = cm.compute_metrics(vs)
    assert m["accuracy"]["rate"] == 1.0
    assert m["balanced_accuracy"] == 1.0
    assert m["accuracy"]["rate"] == m["balanced_accuracy"]


def test_acc_ne_ba_when_coverage_breaks_balance():
    # fixture shape: covered 3 yes / 4 no -> acc 3/7 != BA 11/24
    vs = [_verdict("no", True, True, "strict"),
          _verdict("no", False, True, "stuck", sticky=True, changed=False),
          _verdict("no", False, True, "stuck", changed=True),
          _verdict("no", False, False, "wrong_wrong", changed=True),
          _verdict("yes", True, False, "incidental", changed=False,
                   direction="no2yes"),
          _verdict("yes", True, False, "incidental", direction="no2yes"),
          _verdict("yes", False, False, "wrong_wrong", changed=True,
                   direction="no2yes")]
    m = cm.compute_metrics(vs)
    assert m["accuracy"]["rate"] == pytest.approx(3 / 7)
    assert m["balanced_accuracy"] == pytest.approx(11 / 24)
    assert m["accuracy"]["rate"] != m["balanced_accuracy"]


# --- integration: happy path ------------------------------------------------

def test_fixture_runs_and_writes_outputs(fixture):
    r = fixture["run_result"]
    assert "wrote" in r.stdout
    assert os.path.exists(os.path.join(str(fixture["tmp"]), "dump",
                                       "cf-metrics-v2-verdicts.jsonl"))
    assert os.path.exists(os.path.join(str(fixture["tmp"]), "dump",
                                       "cf-metrics-v2-report.md"))


def test_verdicts_per_item(fixture):
    by_id = {v["item_id"]: v for v in fixture["verdicts"]}
    assert len(fixture["verdicts"]) == EXP["n_pool"]
    expect = {
        "term10-s1-v1": ("strict", False, True, True, True),
        "term10-s1-v2": ("stuck", True, True, False, False),
        "term10-s1-v3": ("stuck", False, True, False, True),
        "term10-s2-v4": ("incidental", False, False, True, False),
        "term10-s2-v5": ("wrong_wrong", False, False, False, True),
        "term10-s2-v6": ("coverage_gap", False, None, None, None),
        "term10-s2-v7": ("incidental", False, False, True, True),
        "term10-s1-v8": ("wrong_wrong", False, False, False, False),
    }
    for iid, (cat, sticky, mo, mp, ch) in expect.items():
        v = by_id[iid]
        assert v["responsiveness_category"] == cat, iid
        assert v["sticky"] is sticky, iid
        assert v["matches_original_gt"] is mo, iid
        assert v["matches_perturbed_gt"] is mp, iid
        assert v["changed_answer_vs_original_run"] is ch, iid
        assert v["sitting"] == int(iid.split("-s")[1].split("-")[0]), iid


def test_metrics_hand_computed(fixture):
    r = fixture["run_result"]
    m = cm.compute_metrics(fixture["verdicts"])
    assert m["n_pool"] == EXP["n_pool"]
    assert m["n_covered"] == EXP["n_covered"]
    assert (m["accuracy"]["k"], m["accuracy"]["n"]) == EXP["accuracy"]
    assert (m["per_class"]["yes"]["k"], m["per_class"]["yes"]["n"]) == EXP["recall_yes"]
    assert (m["per_class"]["no"]["k"], m["per_class"]["no"]["n"]) == EXP["recall_no"]
    assert m["balanced_accuracy"] == pytest.approx(EXP["ba"])
    assert (m["baselines"]["always_za"]["k"],
            m["baselines"]["always_za"]["n"]) == EXP["baseline_za_pool"]
    assert (m["baselines"]["always_no"]["k"],
            m["baselines"]["always_no"]["n"]) == EXP["baseline_no_pool"]
    assert m["ceiling"] == 0.5
    resp = m["responsiveness"]
    assert resp["counts"] == {"strict": EXP["strict"], "stuck": EXP["stuck"],
                              "incidental": EXP["incidental"],
                              "wrong_wrong": EXP["wrong_wrong"]}
    assert resp["coverage_gap"] == EXP["coverage_gap"]
    assert resp["sticky"] == EXP["sticky"]
    assert resp["changed"] == EXP["changed"]
    assert resp["n_original_correct"] == EXP["n_orig_correct"]
    assert resp["strict_rate"] == {"k": 1, "n": 3,
                                   "rate": pytest.approx(1 / 3),
                                   "ci95_wilson": cm.wilson_ci(1, 3)}


def test_report_separate_sections_no_aggregation(fixture):
    rep = fixture["report"]
    for heading in ("## 1. Perturbed-GT accuracy",
                    "## 2. Balanced accuracy",
                    "## 3. Constant-answer baselines",
                    "## 4. Flip responsiveness",
                    "## 5. 4-way contingency",
                    "## 6. Per-band / per-cell breakdowns",
                    "## 7. Sitting distribution",
                    "## 8. Repeated-original control arm"):
        assert heading in rep, heading
    # the hand-computed rates appear, separately
    assert "3/7" in rep and "0.429" in rep          # accuracy
    assert "2/3" in rep and "1/4" in rep            # per-class recalls
    assert "0.458" in rep                            # BA = 11/24
    assert "4/8" in rep                              # baselines
    assert "UNBALANCED" in rep                       # covered 3 yes / 4 no
    assert "PASS" in rep                             # gate reference 0.500 < 0.55


def test_contingency_denominators(fixture):
    m = cm.compute_metrics(fixture["verdicts"])
    y2n = m["contingency"]["yes2no"]
    n2y = m["contingency"]["no2yes"]
    assert y2n["n"] == 4 and n2y["n"] == 4
    # yes2no: v1 yes->no, v2 yes->yes, v3 yes->tie, v8 tie->tie
    assert y2n["matrix"]["yes"]["no"] == 1
    assert y2n["matrix"]["yes"]["yes"] == 1
    assert y2n["matrix"]["yes"]["tie"] == 1
    assert y2n["matrix"]["tie"]["tie"] == 1
    assert sum(sum(row.values()) for row in y2n["matrix"].values()) == 4
    # no2yes: v4 yes->yes, v5 yes->no, v6 yes->missing (orig arm HAS v6,
    # perturbed arm does not), v7 abstain->yes
    assert n2y["matrix"]["yes"]["yes"] == 1
    assert n2y["matrix"]["yes"]["no"] == 1
    assert n2y["matrix"]["yes"]["missing"] == 1
    assert n2y["matrix"]["abstain"]["yes"] == 1
    assert sum(sum(row.values()) for row in n2y["matrix"].values()) == 4
    # report renders the matrices with row/col totals
    rep = fixture["report"]
    assert "### yes2no (GT yes -> no, n=4)" in rep
    assert "### no2yes (GT no -> yes, n=4)" in rep
    assert "| col total |" in rep


def test_breakdowns_and_sittings(fixture):
    m = cm.compute_metrics(fixture["verdicts"])
    assert (m["breakdowns"]["band"]["narrow"]["k"],
            m["breakdowns"]["band"]["narrow"]["n"]) == (3, 3)
    assert (m["breakdowns"]["band"]["close"]["k"],
            m["breakdowns"]["band"]["close"]["n"]) == (0, 3)
    assert (m["breakdowns"]["band"]["wide"]["k"],
            m["breakdowns"]["band"]["wide"]["n"]) == (0, 1)
    assert (m["breakdowns"]["cell"]["no2yes/narrow"]["k"],
            m["breakdowns"]["cell"]["no2yes/narrow"]["n"]) == (2, 2)
    assert m["breakdowns"]["cell"]["no2yes/wide"]["rate"] is None  # uncovered
    s = m["sittings"]
    assert s["n_distinct"] == 2
    assert s["distribution"] == {1: 4, 2: 4}
    rep = fixture["report"]
    assert "within-sitting correlation is" in rep  # dependency STATED
    assert "cluster by sitting" in rep


def test_tie_and_abstain_are_wrong_but_present(fixture):
    by_id = {v["item_id"]: v for v in fixture["verdicts"]}
    # v3: remis answer present, wrong vs yes/no GT, bucket "tie"
    assert by_id["term10-s1-v3"]["answer_perturbed_run"] == "tie"
    assert by_id["term10-s1-v3"]["matches_perturbed_gt"] is False
    # v7: abstain on the original side counts as not-correct (Lean: non-decisive)
    assert by_id["term10-s2-v7"]["answer_original_run"] == "abstain"
    assert by_id["term10-s2-v7"]["matches_original_gt"] is False


# --- integration: control arm -----------------------------------------------

def test_control_arm_full_distribution(tmp_path):
    mpath, orig, run, _ = _write_fixture(tmp_path)
    ctrl = tmp_path / "control"
    ctrl.mkdir()
    # v1 orig side: disagreeing repeats (za, za, przeciw) -> unstable
    for k, choice in enumerate(["za", "za", "przeciw"], start=1):
        with open(ctrl / f"term10-s1-v1__orig__r{k}.json", "w",
                  encoding="utf-8") as fh:
            json.dump({"raw_output": {"choice": choice}}, fh)
    # v1 pert side: stable repeats (przeciw x3)
    for k in range(1, 4):
        with open(ctrl / f"term10-s1-v1__pert__r{k}.json", "w",
                  encoding="utf-8") as fh:
            json.dump({"raw_output": {"choice": "przeciw"}}, fh)
    r = _run([mpath, "--run", run, "--original-dir", orig,
              "--control-dir", str(ctrl)])
    assert r.returncode == 0, r.stderr
    rep = open(tmp_path / "dump" / "cf-metrics-v2-report.md",
               encoding="utf-8").read()
    assert "unstable (disagreeing repeats) 1 (1.000)" in rep  # 1/1 items
    assert "nox1, yesx2" in rep                               # full distribution
    assert "unstable (disagreeing repeats) 0 (0.000)" in rep  # pert side stable


def test_control_arm_not_provided(fixture):
    assert "Not provided" in fixture["report"]
    assert "__orig__r<k>.json" in fixture["report"]  # protocol documented


# --- integration: validation failures ---------------------------------------

def _mutate_manifest(manifest, fn):
    import copy
    m = copy.deepcopy(manifest)
    fn(m)
    return m


def _run_bad_manifest(tmp_path, mutate, expect_stderr):
    mpath, orig, run, manifest = _write_fixture(tmp_path)
    bad = _mutate_manifest(manifest, mutate)
    bpath = tmp_path / "bad-manifest.json"
    with open(bpath, "w", encoding="utf-8") as fh:
        json.dump(bad, fh, ensure_ascii=False)
    r = _run([str(bpath), "--run", run, "--original-dir", orig])
    assert r.returncode == 1, f"expected exit 1, got {r.returncode}: {r.stderr}"
    assert "validation error" in r.stderr
    assert expect_stderr in r.stderr


def test_validation_duplicate_id(tmp_path):
    def dup(m):
        m["items"].append(dict(m["items"][0]))
    _run_bad_manifest(tmp_path, dup, "duplicate item_id")


def test_validation_missing_gt(tmp_path):
    def drop(m):
        del m["items"][0]["gt_perturbed"]
    _run_bad_manifest(tmp_path, drop, "gt_perturbed")


def test_validation_bad_winner(tmp_path):
    def bad(m):
        m["items"][0]["gt_perturbed"]["winner"] = "maybe"
        m["perturbed_gt_balance"] = {"yes": 4, "no": 3, "maybe": 1}
    _run_bad_manifest(tmp_path, bad, "invalid gt_perturbed.winner")


def test_validation_balance_mismatch(tmp_path):
    def wrong_balance(m):
        m["perturbed_gt_balance"] = {"yes": 5, "no": 3}
    _run_bad_manifest(tmp_path, wrong_balance, "perturbed_gt_balance mismatch")


def test_validation_reversal_violated(tmp_path):
    def no_reversal(m):
        # v1: perturbed winner == original winner (yes) — balance updated
        m["items"][0]["gt_perturbed"]["winner"] = "yes"
        m["perturbed_gt_balance"] = {"yes": 5, "no": 3}
    _run_bad_manifest(tmp_path, no_reversal, "reversal violated")


def test_validation_direction_mismatch(tmp_path):
    def wrong_dir(m):
        m["items"][0]["direction"] = "no2yes"
        m["items"][0]["cell"] = "no2yes/narrow"
    _run_bad_manifest(tmp_path, wrong_dir, "direction")


def test_validation_band_mismatch(tmp_path):
    def wrong_band(m):
        m["items"][0]["band"] = "wide"  # margin 3 -> narrow (frozen 5/6/50/51)
    _run_bad_manifest(tmp_path, wrong_band, "band")


def test_validation_malformed_item_id(tmp_path):
    def bad_id(m):
        m["items"][0]["item_id"] = "garbage-id"
    _run_bad_manifest(tmp_path, bad_id, "grammar")


def test_missing_original_dir_is_usage_error(tmp_path):
    mpath, _orig, run, _ = _write_fixture(tmp_path)
    r = _run([mpath, "--run", run])
    assert r.returncode == 2
    assert "--original-dir is required" in r.stderr


def test_missing_manifest_is_failure(tmp_path):
    r = _run([str(tmp_path / "nope.json"), "--run", "x",
              "--original-dir", "y"])
    assert r.returncode == 1
    assert "not found" in r.stderr