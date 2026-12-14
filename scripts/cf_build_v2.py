#!/usr/bin/env python3
"""Build the #22 class-balanced counterfactual flip pool (V2).

Issue #22 (follow-up to the #15 spike): the #15 flip pool could not separate
input-reliance from the responder's ZA-bias — on 108 winner-reversing
perturbations the model answered `za` 108/108, so "follows perturbed GT
0.630" equals the always-`za` baseline (balanced accuracy 0.500). A positive
claim about input reliance requires a design where a constant answer does not
trivially succeed: the perturbed-GT distribution must be class-balanced.

Design decisions (frozen before implementation, recorded in the #22 ledger):

1. STRATIFICATION — cells are flip direction x seed-margin band:
     direction: `yes2no` (original GT yes -> perturbed no) /
                `no2yes` (original GT no  -> perturbed yes)
     band:      narrow (|margin| <= 5) / close (6..50) / wide (>= 51)
   = 6 cells. The perturbed GT is ALWAYS the exact opposite of the original
   GT (see 2.), so stratifying by perturbed GT is equivalent to stratifying
   by direction with the labels swapped; the 60/60 balance demanded by #22
   is a balance on the PERTURBED GT, i.e. 60 items per direction.

2. REVERSAL IS MATHEMATICAL, NOT EMPIRICAL — the flip converts
   k = floor(|margin|/2) + 1 winning-side track records to the losing value.
   The new seed margin is margin - 2k (yes-winner) or margin + 2k
   (no-winner), which lands on -2/-1 or +2/+1 respectively: strictly on
   the opposite side of zero, so the winner always reverses (and the
   result is never a tie). Tracks are unchanged by the flip (club record
   counts do not change), so eligibility is stable. The builder still
   asserts `gt_perturbed.winner != gt_original.winner` per item — the
   assertion pins the seed_rule contract, it is not the proof.

3. TARGETS — the DIRECTION budget is primary (issue #22: "perturbed GT
   60 yes / 60 no, or as pool allows"): DIRECTION_TARGET = 60 per
   direction. Each cell first gets a FLOOR of CELL_FLOOR = 20 (band
   stratification); then each direction is topped up to its budget from
   its cells with remaining eligible, band order narrow -> close -> wide
   (narrow first: smallest margins carry the most signal; close before
   wide). Shortfalls are recorded per cell (generated < floor) and per
   direction (generated < target) with a reason. Real-data note: the
   term-10 narrow band holds only 18 eligible divisions in total (4
   yes2no + 14 no2yes), so the floor pass alone leaves the directions
   unbalanced (44 vs 54 on the first real build — constant-answer ceiling
   0.551, which the gate REJECTED); the top-up is what makes 60/60
   reachable.

4. SEED — SEED_V2 = 20261214, distinct from the #15 seed (20261027).
   Per-item flip seeds are SHA-256-derived from (SEED_V2, item_id) —
   stable across processes (Python hash() is salted and is NOT used).
   Overlap with the #15 pool is allowed (a different seed flips different
   records of possibly the same division); the overlap count is recorded
   in the manifest when --cf15-manifest is given.

5. THE #15 ARTIFACTS STAY UNTOUCHED — #22 keeps all 208 #15 answers as the
   negative/diagnostic result. Outputs use -v2 names; nothing is overwritten.

Eligibility (per division, computed UP FRONT so cell counts reflect what is
actually shippable): non-tie, method == "majority", and the number of
eligible records (track-club records on the winning side) >= k.

Usage:
  python3 scripts/cf_build_v2.py [--repo ~/sejmbench] [--dump ~/sejm-dump]
                                 [--out ~/cf-dump-v2]
                                 [--cf15-manifest ~/cf-dump/manifest-cf.json]
"""
import argparse
import hashlib
import json
import os
import random
import sys
from collections import Counter

SEED_V2 = 20261214
DIRECTIONS = ("yes2no", "no2yes")
BANDS = ("narrow", "close", "wide")
CELLS = tuple((d, b) for d in DIRECTIONS for b in BANDS)
CELL_FLOOR = 20        # band stratification floor per cell
DIRECTION_TARGET = 60  # primary budget (issue #22: 60/60 perturbed GT)
SHORTFALL_REASON = ("insufficient eligible population in the frozen term-10 "
                    "frame (non-tie, majority, winning-side track records >= k)")


def band_of(abs_margin: int) -> str:
    if abs_margin <= 5:
        return "narrow"
    if abs_margin <= 50:
        return "close"
    return "wide"


def direction_of(orig_winner: str) -> str:
    # the perturbed GT is always the opposite (design decision 2)
    return "yes2no" if orig_winner == "yes" else "no2yes"


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    default_repo = os.path.dirname(here)
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=default_repo)
    ap.add_argument("--dump", default=os.path.expanduser("~/sejm-dump"))
    ap.add_argument("--out", default=os.path.expanduser("~/cf-dump-v2"))
    ap.add_argument("--cf15-manifest", default=None,
                    help="optional #15 manifest-cf.json; records the item overlap")
    args = ap.parse_args()

    sys.path.insert(0, args.repo)
    sys.path.insert(0, here)
    import seed_rule  # noqa: E402
    from cf_build import (apply_flip, compute_ground_truth, mask_hits,
                          records_sha, stable_item_seed)

    ids_path = os.path.join(args.repo, "docs", "population", "ids-term10.txt")
    dump_path = os.path.join(args.dump, "divisions_3_10.jsonl")
    os.makedirs(args.out, exist_ok=True)

    ids = set()
    with open(ids_path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                t, s, v = line.strip().split(":")
                ids.add(f"term{t}-s{s}-v{v}")

    divisions = {}
    with open(dump_path, encoding="utf-8") as fh:
        for line in fh:
            d = json.loads(line)
            item_id = f"term{d['term']}-s{d['sitting']}-v{d['votingNumber']}"
            if item_id in ids:
                divisions[item_id] = d
    print(f"loaded {len(divisions)} term-10 divisions", file=sys.stderr)

    # --- classify the eligible population UP FRONT (design decision 5) -----
    # cell -> list of (item_id, k, direction, band, gt0, eligible_count)
    cells = {c: [] for c in CELLS}
    for item_id in sorted(divisions):
        d = divisions[item_id]
        gt0 = compute_ground_truth(d)
        sr = gt0  # compute_ground_truth returns winner/tie/method/seed_margin
        if sr["tie"] or sr["method"] != "majority":
            continue  # ties: no clean flip (same exclusion as #15)
        margin = sr["seed_margin"]
        band = band_of(abs(margin))
        direction = direction_of(sr["winner"])
        votes = d["votes"]
        cnt = Counter(v["club"] for v in votes)
        tracks = {c for c, n in cnt.items() if n >= seed_rule.MIN_TRACK_RECORDS}
        win_vote = "YES" if sr["winner"] == "yes" else "NO"
        eligible = sum(1 for v in votes
                       if v["club"] in tracks and v["vote"] == win_vote)
        k = abs(margin) // 2 + 1
        if eligible < k:
            continue  # cannot flip enough records: not shippable
        cells[(direction, band)].append((item_id, k, direction, band, gt0, eligible))

    for c in CELLS:
        print(f"cell {c[0]}/{c[1]}: eligible={len(cells[c])}", file=sys.stderr)

    # --- deterministic selection: floor pass, then direction top-up --------
    rng = random.Random(SEED_V2)
    all_ids = sorted(divisions)
    rng.shuffle(all_ids)
    order = {iid: i for i, iid in enumerate(all_ids)}

    chosen = {}   # item_id -> cell info

    def _take(item_id, k, direction, band, gt0, eligible):
        chosen[item_id] = {"k": k, "direction": direction, "band": band,
                           "gt0": gt0, "eligible": eligible}

    # pass 1: cell floor (band stratification)
    for c in CELLS:
        pool = sorted(cells[c], key=lambda t: order[t[0]])
        for entry in pool[:CELL_FLOOR]:
            _take(*entry)

    # pass 2: direction budget top-up (narrow -> close -> wide within the
    # direction; the narrow band is structurally tiny — 4 + 14 eligible on
    # the real term-10 frame — so the floor pass alone leaves the directions
    # unbalanced and the leakage gate rejects the pool)
    for direction in DIRECTIONS:
        taken = sum(1 for v in chosen.values() if v["direction"] == direction)
        for band in BANDS:
            if taken >= DIRECTION_TARGET:
                break
            pool = sorted(cells[(direction, band)], key=lambda t: order[t[0]])
            for entry in pool:
                if taken >= DIRECTION_TARGET:
                    break
                if entry[0] in chosen:
                    continue
                _take(*entry)
                taken += 1

    # --- build the perturbed set -------------------------------------------
    manifest_entries = []
    out_rows = []
    for item_id in sorted(chosen):
        info = chosen[item_id]
        d = divisions[item_id]
        gt0 = info["gt0"]
        src_sha = records_sha(d["votes"])
        votes = [dict(v) for v in d["votes"]]
        entry = {"item_id": item_id, "perturbation": "flip",
                 "source_url": (f"https://api.sejm.gov.pl/sejm/term{d['term']}/"
                                f"votings/{d['sitting']}/{d['votingNumber']}"),
                 "records_sha256_original": src_sha,
                 "gt_original": gt0,
                 "direction": info["direction"],
                 "band": info["band"],
                 "cell": f"{info['direction']}/{info['band']}"}
        dp = dict(d)
        cnt = Counter(v["club"] for v in votes)
        tracks = {c for c, n in cnt.items() if n >= seed_rule.MIN_TRACK_RECORDS}
        win_vote = "YES" if gt0["winner"] == "yes" else "NO"
        lose_vote = "NO" if win_vote == "YES" else "YES"
        eligible_idx = [i for i, v in enumerate(votes)
                        if v["club"] in tracks and v["vote"] == win_vote]
        k = info["k"]
        assert len(eligible_idx) >= k, f"eligibility regressed: {item_id}"
        item_seed = stable_item_seed(SEED_V2, item_id)
        pick_rng = random.Random(item_seed)
        flipped_idx = sorted(pick_rng.sample(eligible_idx, k))
        # same index contracts as #15 (MaskBridge certificate hypotheses)
        assert len(flipped_idx) == k, f"quota mismatch: {item_id}"
        assert mask_hits(votes, flipped_idx) == len(flipped_idx), \
            f"index contract violated: {item_id}"
        votes = apply_flip(votes, flipped_idx, lose_vote)
        entry["params"] = {"k_flipped": k, "from": win_vote, "to": lose_vote,
                           "flip_seed": item_seed,
                           "flipped_record_indices": flipped_idx}
        dp["votes"] = votes
        # headline counters recomputed from the modified records (as #15)
        tally = Counter(v["vote"] for v in votes)
        dp["yes"] = tally.get("YES", 0)
        dp["no"] = tally.get("NO", 0)
        dp["abstain"] = tally.get("ABSTAIN", 0)
        gt1 = compute_ground_truth(dp)
        # design decision 2: reversal is mathematical; the assertion pins it
        assert gt1["winner"] != gt0["winner"], f"flip failed to flip: {item_id}"
        assert gt1["winner"] == ("no" if gt0["winner"] == "yes" else "yes"), \
            f"perturbed GT is not the opposite: {item_id}"
        entry["gt_perturbed"] = gt1
        entry["records_sha256_perturbed"] = records_sha(dp["votes"])
        manifest_entries.append(entry)
        out_rows.append(dp)

    jsonl_name = "divisions_cf_v2.jsonl"
    jsonl_path = os.path.join(args.out, jsonl_name)
    with open(jsonl_path, "w", encoding="utf-8") as fh:
        for dp in out_rows:
            fh.write(json.dumps(dp, ensure_ascii=False, sort_keys=True) + "\n")
    with open(os.path.join(args.out, "ids-cf-v2.txt"), "w", encoding="utf-8") as fh:
        for dp in out_rows:
            fh.write(f"{dp['term']}:{dp['sitting']}:{dp['votingNumber']}\n")

    jsonl_sha = hashlib.sha256(open(jsonl_path, "rb").read()).hexdigest()

    perturbed_winner = Counter(e["gt_perturbed"]["winner"] for e in manifest_entries)
    direction_counts = Counter(e["direction"] for e in manifest_entries)

    cell_report = {}
    for c in CELLS:
        generated = sum(1 for e in manifest_entries
                        if e["cell"] == f"{c[0]}/{c[1]}")
        available = len(cells[c])
        cell_report[f"{c[0]}/{c[1]}"] = {
            "floor_target": CELL_FLOOR,
            "generated": generated,
            "eligible_population": available,
            "shortfall_reason": (SHORTFALL_REASON if generated < CELL_FLOOR
                                 else None),
        }
    direction_report = {}
    for d in DIRECTIONS:
        generated = sum(1 for e in manifest_entries if e["direction"] == d)
        direction_report[d] = {
            "target": DIRECTION_TARGET,
            "generated": generated,
            "shortfall_reason": (SHORTFALL_REASON
                                 if generated < DIRECTION_TARGET else None),
        }

    overlap = None
    if args.cf15_manifest:
        with open(args.cf15_manifest, encoding="utf-8") as fh:
            m15 = json.load(fh)
        ids15 = {e["item_id"] for e in m15["items"]}
        ids_v2 = {e["item_id"] for e in manifest_entries}
        overlap = {"n": len(ids15 & ids_v2),
                   "note": ("overlap allowed by design: a different seed flips "
                            "different records of possibly the same division")}

    manifest = {
        "kind": "sejmbench-counterfactual-v2",
        "issue": 22,
        "seed": SEED_V2,
        "base_population": "ids-term10.txt (5,137; docs/population)",
        "synthetic_derived": True,
        "jsonl": {"name": jsonl_name, "sha256": jsonl_sha,
                  "rows": len(out_rows)},
        "cells": cell_report,
        "directions": direction_report,
        "cell_floor": CELL_FLOOR,
        "direction_target": DIRECTION_TARGET,
        "perturbed_gt_balance": dict(perturbed_winner),
        "flip_direction_balance": dict(direction_counts),
        "overlap_with_issue15": overlap,
        "gt_source": "seed_rule.compute_metric (repo seed_rule.py) on perturbed records",
        "notes": [
            "Class-balanced flip pool (issue #22): the perturbed-GT "
            "distribution is balanced by construction so a constant-answer "
            "predictor cannot win; the leakage gate "
            "(scripts/cf_leakage_check.py) enforces ceiling < 0.55 before "
            "any run.",
            "The perturbed GT is always the exact opposite of the original "
            "GT (flip k = floor(|margin|/2)+1 forces margin -2 or -1); "
            "asserted per item.",
            "Per-item seeds are SHA-256-derived from (SEED_V2, item_id) — "
            "stable across processes (hash() is salted).",
            "Headline counters of flipped items are recomputed from the "
            "modified records; the original counters would be false.",
            "The #15 spike artifacts (208 items, seed 20261027) are kept "
            "unmodified as the negative/diagnostic result.",
        ],
        "items": manifest_entries,
    }
    manifest_path = os.path.join(args.out, "manifest-cf-v2.json")
    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=1, sort_keys=True)
    manifest_sha = hashlib.sha256(open(manifest_path, "rb").read()).hexdigest()
    with open(os.path.join(args.out, "manifest-cf-v2.sha256"), "w") as fh:
        fh.write(f"{manifest_sha}  manifest-cf-v2.json\n")
        fh.write(f"{jsonl_sha}  {jsonl_name}\n")
    with open(os.path.join(args.out, "README-CF-V2.md"), "w", encoding="utf-8") as fh:
        fh.write("""# Counterfactual V2 pool (issue #22) — SYNTHETIC DERIVED DATA

Class-balanced flip pool derived from the official Sejm API mirror by
deterministic perturbation (seed 20261214). These records are NOT official
votes: modified records must never enter the benchmark corpus, the fixture
manifest, or any accuracy scorecard (DATA_LICENSE.md, "Synthetic derived
data"). Each item's provenance: original division (source_url + records
sha256), perturbation parameters, perturbed-records sha256, and GT
recomputed with the frozen seed_rule.

The pool is stratified by flip direction x seed-margin band (6 cells;
floor 20 per cell, direction budget 60 per direction so the perturbed-GT
distribution is class-balanced); the leakage gate
(scripts/cf_leakage_check.py, hard gate since #22) must pass on the
shipped manifest before any model run.
""")
    print(f"WROTE {len(out_rows)} items to {args.out}", file=sys.stderr)
    print(f"jsonl sha256 {jsonl_sha}", file=sys.stderr)
    print(f"manifest sha256 {manifest_sha}", file=sys.stderr)


if __name__ == "__main__":
    main()