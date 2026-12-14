"""Tests for the #22 class-balanced counterfactual pool (V2) + leakage GATE.

Covers issue #22 acceptance criteria AC1 (class-balanced flip pool,
stratified, shortfalls documented) and AC2 (leakage check gates the pool:
constant-answer ceiling < 0.55, plus manifest validation). The gate's
negative controls include the #15 pool shape (68/40 → ceiling 0.630),
which must FAIL — the gate is not a tautology.
"""
import hashlib
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "scripts", "cf_build_v2.py")
GATE = os.path.join(ROOT, "scripts", "cf_leakage_check.py")

# (yes, no) per cell — margins: narrow |m|<=5, close 6..50, wide >=51;
# yes2no cells are yes-majority, no2yes cells are no-majority.
CELL_SPECS = {
    ("yes2no", "narrow"): (52, 48),
    ("yes2no", "close"): (115, 85),
    ("yes2no", "wide"): (300, 100),
    ("no2yes", "narrow"): (48, 52),
    ("no2yes", "close"): (85, 115),
    ("no2yes", "wide"): (100, 300),
}


def _division(vn, yes, no):
    votes = ([{"MP": j, "club": "A", "vote": "YES"} for j in range(yes)]
             + [{"MP": 1000 + j, "club": "B", "vote": "NO"} for j in range(no)])
    return {
        "term": 10, "sitting": 1, "votingNumber": vn,
        "date": "2025-01-01T12:00:00", "title": f"t{vn}", "topic": None,
        "description": None, "kind": "ELECTRONIC",
        "yes": yes, "no": no, "abstain": 0, "notParticipating": 0,
        "present": 0, "totalVoted": yes + no, "sittingDay": 1,
        "votes": votes,
    }


def _make_fixture_repo(tmp_path, per_cell, narrow_count=None):
    """Minimal repo: seed_rule importable, ids list, synthetic dump with
    `per_cell` eligible divisions in each of the 6 cells (or `narrow_count`
    in the narrow cells when given)."""
    repo = tmp_path / "repo"
    (repo / "docs" / "population").mkdir(parents=True)
    with open(os.path.join(ROOT, "seed_rule.py"), encoding="utf-8") as fh:
        src = fh.read()
    (repo / "seed_rule.py").write_text(src, encoding="utf-8")
    rows = []
    vn = 0
    for (direction, band), (yes, no) in CELL_SPECS.items():
        n = narrow_count if (band == "narrow" and narrow_count is not None) \
            else per_cell
        for _ in range(n):
            vn += 1
            rows.append(_division(vn, yes, no))
    dump = tmp_path / "dump"
    dump.mkdir()
    with open(dump / "divisions_3_10.jsonl", "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(repo / "docs" / "population" / "ids-term10.txt", "w") as fh:
        for r in rows:
            fh.write(f"{r['term']}:{r['sitting']}:{r['votingNumber']}\n")
    return str(repo), str(dump)


def _run(cmd, env_extra=None, timeout=600):
    env = dict(os.environ)
    if env_extra:
        env.update(env_extra)
    r = subprocess.run(cmd, capture_output=True, text=True, env=env,
                       timeout=timeout)
    return r


def _run_build(repo, dump, out, env_extra=None):
    r = _run([sys.executable, BUILD, "--repo", repo, "--dump", dump,
              "--out", out], env_extra)
    assert r.returncode == 0, r.stderr
    return r


@pytest.fixture(scope="module")
def full_repo_dump(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("cfv2_full")
    return _make_fixture_repo(tmp, per_cell=20)


@pytest.fixture(scope="module")
def full_out(full_repo_dump):
    repo, dump = full_repo_dump
    tmp = full_repo_dump[0]
    out = os.path.join(os.path.dirname(str(tmp)), "out_full")
    os.makedirs(out, exist_ok=True)
    _run_build(repo, dump, out, {"PYTHONHASHSEED": "0"})
    return out


def test_cf_build_v2_byte_identical_across_processes(full_repo_dump):
    repo, dump = full_repo_dump
    base = os.path.dirname(str(repo))
    out1 = os.path.join(base, "det1")
    out2 = os.path.join(base, "det2")
    _run_build(repo, dump, out1, {"PYTHONHASHSEED": "1"})
    _run_build(repo, dump, out2, {"PYTHONHASHSEED": "2"})
    for name in ("manifest-cf-v2.json", "divisions_cf_v2.jsonl",
                 "ids-cf-v2.txt", "manifest-cf-v2.sha256"):
        a = open(os.path.join(out1, name), "rb").read()
        b = open(os.path.join(out2, name), "rb").read()
        assert a == b, f"{name} differs between processes"
    manifest = json.loads(open(os.path.join(out1, "manifest-cf-v2.json")).read())
    jl = open(os.path.join(out1, "divisions_cf_v2.jsonl"), "rb").read()
    assert manifest["jsonl"]["sha256"] == hashlib.sha256(jl).hexdigest()


def test_cf_build_v2_balance_and_cells(full_out):
    manifest = json.loads(open(os.path.join(full_out, "manifest-cf-v2.json")).read())
    # 6 cells, floor 20 each, no shortfalls when the pool allows
    assert manifest["cells"].keys() == {
        "yes2no/narrow", "yes2no/close", "yes2no/wide",
        "no2yes/narrow", "no2yes/close", "no2yes/wide"}
    for cell, rep in manifest["cells"].items():
        assert rep["floor_target"] == 20
        assert rep["generated"] == 20, cell
        assert rep["shortfall_reason"] is None, cell
    # direction budget 60/60 met exactly (no top-up needed on this fixture)
    for d, rep in manifest["directions"].items():
        assert rep["target"] == 60
        assert rep["generated"] == 60, d
        assert rep["shortfall_reason"] is None, d
    # 60/60 on the PERTURBED GT (the balance #22 demands)
    assert manifest["perturbed_gt_balance"] == {"yes": 60, "no": 60}
    assert manifest["flip_direction_balance"] == {"yes2no": 60, "no2yes": 60}
    assert manifest["jsonl"]["rows"] == 120
    for e in manifest["items"]:
        assert e["perturbation"] == "flip"
        assert e["gt_perturbed"]["winner"] != e["gt_original"]["winner"]
        assert e["direction"] == ("yes2no" if e["gt_original"]["winner"] == "yes"
                                  else "no2yes")
        assert e["cell"] == f"{e['direction']}/{e['band']}"
        assert e["band"] == ("narrow" if abs(e["gt_original"]["seed_margin"]) <= 5
                             else "close" if abs(e["gt_original"]["seed_margin"]) <= 50
                             else "wide")
        assert "records_sha256_original" in e and "records_sha256_perturbed" in e
        assert e["params"]["k_flipped"] == \
            abs(e["gt_original"]["seed_margin"]) // 2 + 1


def test_cf_build_v2_shortfalls_documented(tmp_path):
    repo, dump = _make_fixture_repo(tmp_path, per_cell=5)
    out = str(tmp_path / "out_small")
    _run_build(repo, dump, out, {"PYTHONHASHSEED": "0"})
    manifest = json.loads(open(os.path.join(out, "manifest-cf-v2.json")).read())
    for cell, rep in manifest["cells"].items():
        assert rep["generated"] == 5, cell
        assert rep["eligible_population"] == 5, cell
        assert rep["shortfall_reason"], cell
    # direction budget unmet (pool exhausted) — shortfall documented
    for d, rep in manifest["directions"].items():
        assert rep["target"] == 60
        assert rep["generated"] == 15, d
        assert rep["shortfall_reason"], d
    # balanced despite the shortfall: 15/15 on the perturbed GT
    assert manifest["perturbed_gt_balance"] == {"yes": 15, "no": 15}


def _hand_manifest(items, balance=None, jsonl_section=None):
    m = {"kind": "sejmbench-counterfactual-v2", "issue": 22,
         "items": items}
    if balance is not None:
        m["perturbed_gt_balance"] = balance
    if jsonl_section is not None:
        m["jsonl"] = jsonl_section
    return m


def _flip_item(iid, orig, pert):
    return {"item_id": iid, "perturbation": "flip",
            "gt_original": {"winner": orig}, "gt_perturbed": {"winner": pert}}


def test_cf_build_v2_topup_balances_directions(tmp_path):
    # narrow cells hold only 4 eligible each: the floor pass leaves the
    # directions unbalanced (4+20+20 = 44 per direction); the top-up must
    # bring each direction to its 60 budget from close/wide, restoring
    # 60/60 — the exact failure mode the real term-10 frame exhibits.
    repo, dump = _make_fixture_repo(tmp_path, per_cell=30, narrow_count=4)
    out = str(tmp_path / "out_topup")
    _run_build(repo, dump, out, {"PYTHONHASHSEED": "0"})
    manifest = json.loads(open(os.path.join(out, "manifest-cf-v2.json")).read())
    for d in ("yes2no", "no2yes"):
        rep = manifest["directions"][d]
        assert rep["target"] == 60
        assert rep["generated"] == 60, d
        assert rep["shortfall_reason"] is None, d
    assert manifest["perturbed_gt_balance"] == {"yes": 60, "no": 60}
    assert manifest["jsonl"]["rows"] == 120
    # narrow cells keep their shortfall; close/wide absorb the top-up
    for d in ("yes2no", "no2yes"):
        assert manifest["cells"][f"{d}/narrow"]["generated"] == 4
        assert manifest["cells"][f"{d}/narrow"]["shortfall_reason"]
        assert manifest["cells"][f"{d}/close"]["generated"] >= 20
        assert manifest["cells"][f"{d}/wide"]["generated"] >= 20


def test_cf_leakage_gate_passes_on_balanced_pool(full_out):
    r = _run([sys.executable, GATE, os.path.join(full_out, "manifest-cf-v2.json")])
    assert r.returncode == 0, r.stdout + r.stderr
    assert "PASS" in r.stdout


def test_cf_leakage_gate_fails_constant_ceiling(tmp_path):
    # the #15 pool shape: 68/40 → constant-za ceiling 0.630 >= 0.55 → FAIL.
    # Non-vacuity control: the gate must reject exactly the pool that made
    # the #15 leakage criterion un-tickable.
    items = [_flip_item(f"term10-s1-v{i}", "no", "yes") for i in range(68)]
    items += [_flip_item(f"term10-s1-v{i}", "yes", "no") for i in range(68, 108)]
    m = _hand_manifest(items, balance={"yes": 68, "no": 40})
    p = tmp_path / "manifest-cf.json"
    p.write_text(json.dumps(m))
    r = _run([sys.executable, GATE, str(p)])
    assert r.returncode == 1
    assert "0.630" in r.stderr or "FAIL" in r.stderr


def test_cf_leakage_gate_validation_failures(tmp_path, full_out):
    # (a) duplicate item_id
    items = [_flip_item("term10-s1-v1", "no", "yes"),
             _flip_item("term10-s1-v1", "yes", "no")]
    p = tmp_path / "m_dup.json"
    p.write_text(json.dumps(_hand_manifest(items, balance={"yes": 1, "no": 1})))
    assert _run([sys.executable, GATE, str(p)]).returncode == 1

    # (b) missing gt_perturbed
    items = [{"item_id": "term10-s1-v1", "perturbation": "flip",
              "gt_original": {"winner": "no"}}]
    p = tmp_path / "m_nogt.json"
    p.write_text(json.dumps(_hand_manifest(items)))
    assert _run([sys.executable, GATE, str(p)]).returncode == 1

    # (c) class-count mismatch (declared balance != recomputed)
    items = [_flip_item(f"term10-s1-v{i}", "no", "yes") for i in range(3)]
    p = tmp_path / "m_mismatch.json"
    p.write_text(json.dumps(_hand_manifest(items, balance={"yes": 99, "no": 1})))
    assert _run([sys.executable, GATE, str(p)]).returncode == 1

    # (d) jsonl sha mismatch (explicit --jsonl, tampered copy)
    src = open(os.path.join(full_out, "divisions_cf_v2.jsonl"), "rb").read()
    tampered = tmp_path / "tampered.jsonl"
    tampered.write_bytes(src + b"\n")  # one extra row → sha + rows differ
    r = _run([sys.executable, GATE, os.path.join(full_out, "manifest-cf-v2.json"),
              "--jsonl", str(tampered)])
    assert r.returncode == 1

    # (e) manifest missing
    assert _run([sys.executable, GATE, str(tmp_path / "nope.json")]).returncode == 1

    # (f) no flip items — nothing to gate
    items = [{"item_id": "term10-s1-v1", "perturbation": "reorder",
              "gt_original": {"winner": "yes"}, "gt_perturbed": {"winner": "yes"}}]
    p = tmp_path / "m_noflip.json"
    p.write_text(json.dumps(_hand_manifest(items)))
    assert _run([sys.executable, GATE, str(p)]).returncode == 1