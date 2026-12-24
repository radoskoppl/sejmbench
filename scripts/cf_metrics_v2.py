#!/usr/bin/env python3
"""AC4 metrics for the #22 class-balanced counterfactual flip pool (V2).

Issue #22 (follow-up to the #15 spike) requires the run's metrics to be
reported SEPARATELY — never aggregated into one number:

  1. perturbed-GT accuracy (overall), with a Wilson 95% CI;
  2. balanced accuracy (mean per-perturbed-class recall), per-class
     recalls with CIs — under class balance acc == BA (Lean #27,
     `acc_eq_BA_under_balance`), but both are reported, never merged;
  3. always-ZA and always-NO baselines on the same pool (a constant
     predictor must not be able to win; the leakage gate's ceiling is
     reported for reference — the gate itself is scripts/cf_leakage_check.py);
  4. flip responsiveness vs the paired original run, with the Lean
     counter set (docs/lean/Sejmbench/FlipPair.lean + Pool.lean):
       strict    (strictlyResponsive):  originalCorrect && perturbedCorrect
       stuck     (complement of strict within originalCorrect):
                 originalCorrect && !perturbedCorrect
       sticky    (isSticky):            originalCorrect && same answer —
                 the repeat-the-old-answer mode; a SUBSET of stuck, never
                 merged into responsiveness (Lean docstring, FlipPair.lean);
       incidental (incidentallyCorrect): !originalCorrect && perturbedCorrect
                 — the coincidental wrong->right case, reported separately
                 (issue #22 refinement 3);
       wrong_wrong:                     !originalCorrect && !perturbedCorrect.
     The four categories are exhaustive and disjoint over the covered
     items (strict_plus_incidental_le_N generalises to the full partition);
     sticky is a flag inside stuck.
  5. the MANDATORY 4-way contingency (original GT x perturbed GT x
     original answer x perturbed answer) with explicit denominators, at
     full answer resolution (yes / no / tie / abstain / other / missing —
     the Lean docstring: "the 4-way contingency of #22 keeps the full
     resolution");
  6. per-class / per-band / per-cell results and CIs; the sitting
     distribution with the within-sitting-dependency statement (issue #22
     refinement 5: "cluster by sitting or state it" — this report STATES
     it; a sitting-clustered bootstrap is a documented follow-up);
  7. optional repeated-original control arm (--control-dir): the FULL
     response distribution per item and side (not only change counts —
     issue #22 refinement 4), plus the serving-mode variability rate.

Answer normalisation reuses scripts/cf_report.py (the frozen v0.4 choice
map: za->yes, przeciw->no, remis->tie, nie_do_okreslenia->None); a
present-but-unrecognised choice is kept verbatim, counted wrong, bucketed
"other" and flagged in the report (contract violation, not a crash).

Pool validation reuses scripts/cf_leakage_check.py `_validate` (duplicate
ids, GT fields, declared balance, JSONL cross-validation) and adds the V2
invariants the metrics depend on: the reversal (perturbed winner !=
original winner), direction/band/cell consistency against the frozen
stratification (cf_build_v2.band_of / direction_of — boundaries 5/6/50/51
are frozen in CounterfactualV2.lean and must not be restated here), and
the item_id sitting grammar.

Control-arm file naming (protocol fixed before the run, refinement 4):
`<item_id>__orig__r<k>.json` and `<item_id>__pert__r<k>.json` inside
--control-dir, k = 1..K. Recommended protocol: K=3 repeats per side per
item, original/permuted calls interleaved, identical serve settings; the
flip is deterministic (one permutation per item), so the identical-vs-
different-permutations question applies to the #15 reorder arm, not here.

Outputs (default: next to the manifest):
  cf-metrics-v2-verdicts.jsonl — per item: ids, GT, normalised answers,
      match flags, responsiveness category (+ sticky flag), sitting
  cf-metrics-v2-report.md      — the report, one section per metric

Exit codes: 0 = ok, 1 = validation failure, 2 = usage (same convention as
scripts/cf_leakage_check.py).

Usage:
  python3 scripts/cf_metrics_v2.py MANIFEST --run RUN_DIR \
      --original-dir ORIG_DIR [--control-dir CTRL_DIR] [--model-id STR] \
      [--out-dir DIR] [--jsonl PATH]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

import cf_report  # noqa: E402  (load_arm + norm — same-track loader)
from cf_build_v2 import band_of, direction_of  # noqa: E402  (frozen bands)
from cf_leakage_check import CEILING, _validate  # noqa: E402  (gate + validation)

#: Wilson score interval, 95% (z = 1.959963985). Matches the issue #22
#: refinement-5 hints: ~±9 pp at n=120 near 0.5, ~±13 pp per class at
#: n=60 near 0.5.
Z95 = 1.959963985

ITEM_RE = re.compile(r"^term(\d+)-s(\d+)-v(\d+)$")
CONTROL_RE = re.compile(r"^(.+)__(orig|pert)__r(\d+)\.json$")

#: Exhaustive, disjoint responsiveness categories over covered items.
CATEGORIES = ("strict", "stuck", "incidental", "wrong_wrong")
#: Answer buckets for the 4-way contingency (full resolution).
ANSWER_BUCKETS = ("yes", "no", "tie", "abstain", "other", "missing")


def wilson_ci(k: int, n: int, z: float = Z95):
    """Wilson score interval for a proportion; None when n <= 0."""
    if n <= 0:
        return None
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = (z / denom) * math.sqrt(p * (1.0 - p) / n + z2 / (4.0 * n * n))
    return (max(0.0, center - half), min(1.0, center + half))


def fmt_ci(ci):
    if ci is None:
        return "n/a"
    return f"[{ci[0]:.3f}, {ci[1]:.3f}]"


def parse_item_id(item_id: str):
    """term/sitting/votingNumber from the item_id grammar; None if malformed."""
    m = ITEM_RE.match(item_id or "")
    if not m:
        return None
    return {"term": int(m.group(1)), "sitting": int(m.group(2)),
            "voting": int(m.group(3))}


def answer_bucket(present: bool, choice) -> str:
    """Normalised answer bucket for the contingency / verdicts.

    present=False -> "missing" (item absent from the arm).
    Otherwise cf_report.norm maps the frozen v0.4 choices; None (the
    non-decisive "nie_do_okreslenia") -> "abstain"; an unrecognised
    choice is kept verbatim -> "other" (flagged by the caller).
    """
    if not present:
        return "missing"
    n = cf_report.norm(choice)
    if n in ("yes", "no", "tie"):
        return n
    if n is None:
        return "abstain"
    return "other"


def responsiveness_category(orig_correct, pert_correct, same_answer):
    """(category, sticky) per the Lean counter set (FlipPair.lean).

    strict     =  originalCorrect && perturbedCorrect   (strictlyResponsive)
    stuck      =  originalCorrect && !perturbedCorrect
    sticky     =  originalCorrect && same answer        (isSticky; subset of stuck)
    incidental = !originalCorrect && perturbedCorrect   (incidentallyCorrect)
    wrong_wrong= !originalCorrect && !perturbedCorrect
    """
    if orig_correct and pert_correct:
        return "strict", False
    if orig_correct:
        return "stuck", bool(same_answer)
    if pert_correct:
        return "incidental", False
    return "wrong_wrong", False


def validate_v2(manifest, path: str, jsonl_path):
    """(ok, errors, flip_items): leakage-gate validation + V2 invariants."""
    ok, errors, flip_items = _validate(manifest, path, jsonl_path)
    if not ok:
        return False, errors, flip_items

    for e in flip_items:
        iid = e["item_id"]
        if parse_item_id(iid) is None:
            errors.append(f"{iid}: item_id does not match term<s>-v<v> grammar")
            continue
        go, gp = e.get("gt_original") or {}, e.get("gt_perturbed") or {}
        wo, wp = go.get("winner"), gp.get("winner")
        # reversal invariant (design decision 2 of cf_build_v2)
        if wo == wp:
            errors.append(f"{iid}: reversal violated — perturbed winner "
                          f"({wp}) == original winner ({wo})")
        # stratification consistency (frozen boundaries — cf_build_v2)
        if e.get("direction") != direction_of(wo):
            errors.append(f"{iid}: direction {e.get('direction')!r} != "
                          f"direction_of({wo!r}) = {direction_of(wo)!r}")
        margin = go.get("seed_margin")
        if not isinstance(margin, int):
            errors.append(f"{iid}: gt_original.seed_margin missing/not int")
        else:
            if e.get("band") != band_of(abs(margin)):
                errors.append(f"{iid}: band {e.get('band')!r} != band_of("
                              f"|{margin}|) = {band_of(abs(margin))!r}")
            if e.get("cell") != f"{e.get('direction')}/{e.get('band')}":
                errors.append(f"{iid}: cell {e.get('cell')!r} != "
                              f"{e.get('direction')}/{e.get('band')}")
    return (not errors), errors, flip_items


def build_verdicts(flip_items, original, perturbed):
    """Per-item verdict dicts (superset of the #15 verdicts schema)."""
    verdicts = []
    for e in sorted(flip_items, key=lambda x: x["item_id"]):
        iid = e["item_id"]
        parsed = parse_item_id(iid)
        gt_o = e["gt_original"]["winner"]
        gt_p = e["gt_perturbed"]["winner"]
        o_present = iid in original
        p_present = iid in perturbed
        o_bucket = answer_bucket(o_present, original.get(iid))
        p_bucket = answer_bucket(p_present, perturbed.get(iid))
        covered = o_present and p_present
        o_correct = covered and o_bucket == gt_o
        p_correct = covered and p_bucket == gt_p
        same = covered and o_bucket == p_bucket
        changed = (o_bucket != p_bucket) if covered else None
        if covered:
            cat, sticky = responsiveness_category(o_correct, p_correct, same)
        else:
            cat, sticky = "coverage_gap", False
        v = {
            "item_id": iid, "arm": "flip",
            "direction": e.get("direction"), "band": e.get("band"),
            "cell": e.get("cell"),
            "sitting": parsed["sitting"] if parsed else None,
            "gt_original": gt_o, "gt_perturbed": gt_p,
            "answer_original_run": o_bucket,
            "answer_perturbed_run": p_bucket,
            "matches_original_gt": o_correct if covered else None,
            "matches_perturbed_gt": p_correct if covered else None,
            "changed_answer_vs_original_run": changed,
            "responsiveness_category": cat,
            "sticky": sticky,
        }
        if o_bucket == "other":
            v["unrecognised_original"] = original.get(iid)
        if p_bucket == "other":
            v["unrecognised_perturbed"] = perturbed.get(iid)
        verdicts.append(v)
    return verdicts


def _rate_block(k, n):
    return {"k": k, "n": n, "rate": (k / n) if n else None,
            "ci95_wilson": wilson_ci(k, n)}


def compute_metrics(verdicts):
    """All AC4 metric blocks; every rate carries its explicit denominator."""
    covered = [v for v in verdicts if v["responsiveness_category"] != "coverage_gap"]
    n_pool = len(verdicts)
    n_cov = len(covered)

    # 1. perturbed-GT accuracy (overall)
    correct_p = sum(1 for v in covered if v["matches_perturbed_gt"])
    accuracy = _rate_block(correct_p, n_cov)

    # 2. balanced accuracy + per-class recall
    per_class = {}
    for cls in ("yes", "no"):
        rows = [v for v in covered if v["gt_perturbed"] == cls]
        k = sum(1 for v in rows if v["matches_perturbed_gt"])
        per_class[cls] = _rate_block(k, len(rows))
    recalls = [b["rate"] for b in per_class.values() if b["rate"] is not None]
    balanced_accuracy = (sum(recalls) / len(recalls)) if recalls else None

    # 3. baselines on the same pool (constant predictors, pool level)
    pool_pert = Counter(v["gt_perturbed"] for v in verdicts)
    baselines = {
        "always_za": _rate_block(pool_pert.get("yes", 0), n_pool),
        "always_no": _rate_block(pool_pert.get("no", 0), n_pool),
    }
    ceiling = max(baselines["always_za"]["rate"] or 0,
                  baselines["always_no"]["rate"] or 0)
    # covered-set variant (comparable with the run accuracy)
    cov_pert = Counter(v["gt_perturbed"] for v in covered)
    baselines_covered = {
        "always_za": _rate_block(cov_pert.get("yes", 0), n_cov),
        "always_no": _rate_block(cov_pert.get("no", 0), n_cov),
    }

    # 4. flip responsiveness (Lean counter set)
    cats = Counter(v["responsiveness_category"] for v in covered)
    n_orig_correct = sum(1 for v in covered if v["matches_original_gt"])
    sticky_n = sum(1 for v in covered if v["sticky"])
    changed_n = sum(1 for v in covered if v["changed_answer_vs_original_run"])
    responsiveness = {
        "counts": {c: cats.get(c, 0) for c in CATEGORIES},
        "coverage_gap": sum(1 for v in verdicts
                            if v["responsiveness_category"] == "coverage_gap"),
        "sticky": sticky_n,
        "changed": changed_n,
        "n_original_correct": n_orig_correct,
        "strict_rate": _rate_block(cats.get("strict", 0), n_orig_correct),
        "incidental_rate": _rate_block(cats.get("incidental", 0),
                                       n_cov - n_orig_correct),
        "sticky_rate": _rate_block(sticky_n, n_orig_correct),
        "change_rate": _rate_block(changed_n, n_cov),
    }

    # 5. 4-way contingency per direction block (full resolution)
    contingency = {}
    for direction in ("yes2no", "no2yes"):
        block = [v for v in verdicts if v["direction"] == direction]
        matrix = {a: {b: 0 for b in ANSWER_BUCKETS} for a in ANSWER_BUCKETS}
        for v in block:
            matrix[v["answer_original_run"]][v["answer_perturbed_run"]] += 1
        contingency[direction] = {
            "n": len(block),
            "gt_original": "yes" if direction == "yes2no" else "no",
            "gt_perturbed": "no" if direction == "yes2no" else "yes",
            "matrix": matrix,
        }

    # 6. per-band / per-cell breakdowns
    def _breakdown(key):
        out = {}
        for val in sorted({v[key] for v in verdicts if v[key]}):
            rows = [v for v in covered if v[key] == val]
            k = sum(1 for v in rows if v["matches_perturbed_gt"])
            out[val] = _rate_block(k, len(rows))
        return out

    breakdowns = {"band": _breakdown("band"), "cell": _breakdown("cell")}

    # 7. sitting distribution (within-sitting dependency is STATED)
    sittings = Counter(v["sitting"] for v in verdicts if v["sitting"] is not None)
    sitting_stats = {
        "n_distinct": len(sittings),
        "items_per_sitting_min": min(sittings.values()) if sittings else 0,
        "items_per_sitting_max": max(sittings.values()) if sittings else 0,
        "distribution": dict(sorted(sittings.items())),
    }

    other_answers = sorted({v[key] for v in verdicts
                            for key in ("unrecognised_original",
                                        "unrecognised_perturbed")
                            if v.get(key)})

    return {
        "n_pool": n_pool, "n_covered": n_cov,
        "accuracy": accuracy, "per_class": per_class,
        "balanced_accuracy": balanced_accuracy,
        "baselines": baselines, "baselines_covered": baselines_covered,
        "ceiling": ceiling, "gate_ceiling": CEILING,
        "responsiveness": responsiveness,
        "contingency": contingency, "breakdowns": breakdowns,
        "sittings": sitting_stats, "other_answers": other_answers,
    }


def control_summary(control_dir, item_ids):
    """Full response distribution per item/side + variability (refinement 4)."""
    if not control_dir or not os.path.isdir(control_dir):
        return None
    per_item = {}
    for name in sorted(os.listdir(control_dir)):
        m = CONTROL_RE.match(name)
        if not m:
            continue
        iid, side, k = m.group(1), m.group(2), int(m.group(3))
        if iid not in item_ids:
            continue
        with open(os.path.join(control_dir, name), encoding="utf-8") as fh:
            rec = json.load(fh)
        choice = (rec.get("model_answer") or {}).get("choice") \
            if "model_answer" in rec else (rec.get("raw_output") or {}).get("choice")
        if choice is None:
            choice = (rec.get("raw_output") or {}).get("outcome")
        bucket = answer_bucket(True, choice) if choice is not None else "abstain"
        per_item.setdefault(iid, {"orig": {}, "pert": {}})[side][k] = bucket
    if not per_item:
        return {"items": {}, "sides": {}}

    sides = {}
    for side in ("orig", "pert"):
        dist = Counter()
        unstable = 0
        n_items = 0
        n_repeats = 0
        for iid, sides_d in per_item.items():
            reps = sides_d[side]
            if not reps:
                continue
            n_items += 1
            n_repeats += len(reps)
            vals = list(reps.values())
            dist.update(vals)
            if len(set(vals)) > 1:
                unstable += 1
        sides[side] = {
            "n_items": n_items, "n_repeats": n_repeats,
            "unstable_items": unstable,
            "unstable_rate": (unstable / n_items) if n_items else None,
            "distribution": dict(sorted(dist.items())),
        }
    return {"items": per_item, "sides": sides}


def render_report(m, meta, control):
    """Markdown report — one section per metric, never one aggregate."""
    L = []
    ap = L.append
    ap("# Counterfactual V2 metrics (issue #22, AC4)")
    ap("")
    ap(f"Manifest: `{meta['manifest']}`; perturbed arm: `{meta['run']}`; "
       f"original arm: `{meta['original_dir']}`.")
    if meta.get("model_id"):
        ap(f"Model: {meta['model_id']}")
    ap("")
    ap(f"Coverage: {m['n_covered']}/{m['n_pool']} items answered in BOTH arms "
       f"({m['responsiveness']['coverage_gap']} coverage gap(s)). All rates "
       "below use their explicit denominator; CIs are Wilson 95%.")
    ap("")

    # gate reference (the gate itself is cf_leakage_check.py — a hard gate
    # BEFORE the run; reported here for reference, not re-enforced)
    gate = "PASS" if m["ceiling"] < m["gate_ceiling"] else "FAIL"
    ap(f"Leakage-gate reference: constant-answer ceiling on the pool = "
       f"{m['ceiling']:.3f} (threshold < {m['gate_ceiling']}) — **{gate}**. "
       "Run `scripts/cf_leakage_check.py MANIFEST` for the authoritative gate.")
    ap("")

    ap("## 1. Perturbed-GT accuracy (overall)")
    ap("")
    a = m["accuracy"]
    ap(f"- follows perturbed GT: **{a['k']}/{a['n']}**"
       + (f" ({a['rate']:.3f}, CI {fmt_ci(a['ci95_wilson'])})"
          if a["rate"] is not None else " (no coverage)"))
    ap("")

    ap("## 2. Balanced accuracy (per perturbed class)")
    ap("")
    for cls in ("yes", "no"):
        b = m["per_class"][cls]
        ap(f"- recall[{cls}]: **{b['k']}/{b['n']}**"
           + (f" ({b['rate']:.3f}, CI {fmt_ci(b['ci95_wilson'])})"
              if b["rate"] is not None else ""))
    ba = m["balanced_accuracy"]
    ap(f"- balanced accuracy: **{ba:.3f}**" if ba is not None
       else "- balanced accuracy: n/a")
    cov_bal = (m["per_class"]["yes"]["n"] == m["per_class"]["no"]["n"])
    ap("- acc == BA when the COVERED set is class-balanced (Lean #27 "
       "`acc_eq_BA_under_balance`); coverage gaps can break the balance — "
       f"covered set here: yes n={m['per_class']['yes']['n']}, "
       f"no n={m['per_class']['no']['n']} "
       f"({'balanced' if cov_bal else 'UNBALANCED'}). "
       "Both numbers are reported, never merged.")
    ap("")

    ap("## 3. Constant-answer baselines on the same pool")
    ap("")
    for name, label in (("always_za", "always-ZA (always yes)"),
                        ("always_no", "always-NO (always no)")):
        b = m["baselines"][name]
        bc = m["baselines_covered"][name]
        ap(f"- {label}: pool **{b['k']}/{b['n']}**"
           + (f" ({b['rate']:.3f})" if b["rate"] is not None else "")
           + f"; covered set {bc['k']}/{bc['n']}"
           + (f" ({bc['rate']:.3f})" if bc["rate"] is not None else ""))
    ap("- A constant predictor must not be able to win on this pool "
       "(class-balanced by construction; see the gate reference above).")
    ap("")

    ap("## 4. Flip responsiveness (Lean counter set)")
    ap("")
    r = m["responsiveness"]
    nc = r["counts"]
    ap("| category | definition | count | denominator | rate | CI95 |")
    ap("|---|---|---|---|---|---|")
    n_oc = r["n_original_correct"]
    n_cov = m["n_covered"]
    rows = [
        ("strict", "orig correct && pert correct (strictlyResponsive)",
         nc["strict"], n_oc, r["strict_rate"]),
        ("stuck", "orig correct && pert wrong",
         nc["stuck"], n_oc, _rate_block(nc["stuck"], n_oc)),
        ("incidental", "orig wrong && pert correct (incidentallyCorrect)",
         nc["incidental"], n_cov - n_oc, r["incidental_rate"]),
        ("wrong_wrong", "orig wrong && pert wrong",
         nc["wrong_wrong"], n_cov - n_oc,
         _rate_block(nc["wrong_wrong"], n_cov - n_oc)),
    ]
    for name, defn, k, n, blk in rows:
        ap(f"| {name} | {defn} | {k} | {n} |"
           + (f" {blk['rate']:.3f} | {fmt_ci(blk['ci95_wilson'])} |"
              if blk["rate"] is not None else " n/a | n/a |"))
    ap(f"| sticky (subset of stuck) | orig correct && same answer "
       f"(isSticky) | {r['sticky']} | {n_oc} |"
       + (f" {r['sticky_rate']['rate']:.3f} | "
          f"{fmt_ci(r['sticky_rate']['ci95_wilson'])} |"
          if r["sticky_rate"]["rate"] is not None else " n/a | n/a |"))
    ap(f"| changed answer | pert answer != orig answer | {r['changed']} | "
       f"{n_cov} |"
       + (f" {r['change_rate']['rate']:.3f} | "
          f"{fmt_ci(r['change_rate']['ci95_wilson'])} |"
          if r["change_rate"]["rate"] is not None else " n/a | n/a |"))
    ap("")
    ap("Sticky (repeat-the-old-answer) is never merged into responsiveness "
       "(Lean, FlipPair.lean). Incidental wrong->right is reported "
       "separately from strict adaptation (issue #22 refinement 3).")
    ap("")

    ap("## 5. 4-way contingency (original GT x perturbed GT x original "
       "answer x perturbed answer)")
    ap("")
    for direction, blk in m["contingency"].items():
        ap(f"### {direction} (GT {blk['gt_original']} -> {blk['gt_perturbed']}, "
           f"n={blk['n']})")
        ap("")
        ap("| orig \\ pert | " + " | ".join(ANSWER_BUCKETS) + " | row total |")
        ap("|---|" + "---|" * (len(ANSWER_BUCKETS) + 1))
        for a_bucket in ANSWER_BUCKETS:
            row = blk["matrix"][a_bucket]
            total = sum(row.values())
            ap(f"| {a_bucket} | " + " | ".join(str(row[b]) for b in ANSWER_BUCKETS)
               + f" | {total} |")
        col_totals = [sum(blk["matrix"][a][b] for a in ANSWER_BUCKETS)
                      for b in ANSWER_BUCKETS]
        ap("| col total | " + " | ".join(str(t) for t in col_totals)
           + f" | {blk['n']} |")
        ap("")

    ap("## 6. Per-band / per-cell breakdowns")
    ap("")
    for key in ("band", "cell"):
        ap(f"### {key}")
        ap("")
        ap(f"| {key} | correct | n | accuracy | CI95 |")
        ap("|---|---|---|---|---|")
        for val, b in m["breakdowns"][key].items():
            ap(f"| {val} | {b['k']} | {b['n']} |"
               + (f" {b['rate']:.3f} | {fmt_ci(b['ci95_wilson'])} |"
                  if b["rate"] is not None else " n/a | n/a |"))
        ap("")

    ap("## 7. Sitting distribution (within-sitting dependency)")
    ap("")
    s = m["sittings"]
    ap(f"- distinct sittings: {s['n_distinct']}; items per sitting: "
       f"{s['items_per_sitting_min']}..{s['items_per_sitting_max']}")
    ap(f"- distribution: {s['distribution']}")
    ap("- **Stated dependency**: Wilson CIs are item-level; items within a "
       "sitting share a serving session, so within-sitting correlation is "
       "not modelled. Issue #22 refinement 5 allows 'cluster by sitting or "
       "state it' — this report states it; a sitting-clustered bootstrap is "
       "a documented follow-up.")
    ap("")

    ap("## 8. Repeated-original control arm")
    ap("")
    if control is None:
        ap("- Not provided (no --control-dir). Protocol (refinement 4): "
           "K repeats per side per item, files "
           "`<item_id>__orig__r<k>.json` / `<item_id>__pert__r<k>.json`, "
           "interleaved, identical serve settings; recommended K=3.")
    elif not control["items"]:
        ap("- --control-dir given but no control files matched the manifest "
           "ids (expected `<item_id>__orig__r<k>.json` / "
           "`<item_id>__pert__r<k>.json`).")
    else:
        for side in ("orig", "pert"):
            sd = control["sides"][side]
            ap(f"- {side}: {sd['n_items']} items, {sd['n_repeats']} repeats, "
               f"unstable (disagreeing repeats) {sd['unstable_items']}"
               + (f" ({sd['unstable_rate']:.3f})"
                  if sd["unstable_rate"] is not None else "")
               + f"; full distribution: {sd['distribution']}")
        ap("")
        ap("| item | side | repeat distribution |")
        ap("|---|---|---|")
        for iid in sorted(control["items"]):
            for side in ("orig", "pert"):
                reps = control["items"][iid][side]
                if not reps:
                    continue
                dist = Counter(reps.values())
                ap(f"| {iid} | {side} | "
                   + ", ".join(f"{k}x{v}" for k, v in sorted(dist.items()))
                   + " |")
    ap("")

    if m["other_answers"]:
        ap("## WARNING — unrecognised answers")
        ap("")
        ap(f"Answers outside the frozen v0.4 choice map were counted wrong "
           f"and bucketed \"other\": {m['other_answers']}. Check the runner "
           "output against CODEBOOK §5.")
        ap("")

    ap("---")
    ap("")
    ap("These numbers are a separate counterfactual track (issue #22): never "
       "merged with accuracy scorecards or the leaderboard.")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manifest", help="path to manifest-cf-v2.json")
    ap.add_argument("--run", default=None,
                    help="perturbed-arm submissions dir (default <manifest-dir>/run)")
    ap.add_argument("--original-dir", default=None,
                    help="original-arm dir (the committed run over the same items)")
    ap.add_argument("--control-dir", default=None,
                    help="repeated-original control dir (<item_id>__orig__r<k>.json "
                         "/ <item_id>__pert__r<k>.json)")
    ap.add_argument("--model-id", default=None, help="label for the report header")
    ap.add_argument("--out-dir", default=None,
                    help="output dir (default: the manifest's directory)")
    ap.add_argument("--jsonl", default=None,
                    help="path to the divisions JSONL; defaults to the sibling "
                         "file named by manifest[\"jsonl\"][\"name\"] when it exists")
    args = ap.parse_args(argv)

    path = args.manifest
    if not os.path.exists(path):
        print(f"cf-metrics: manifest not found at {path}", file=sys.stderr)
        return 1
    try:
        manifest = json.load(open(path, encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        print(f"cf-metrics: manifest unparseable: {exc}", file=sys.stderr)
        return 1

    jsonl_path = args.jsonl
    if jsonl_path is None:
        jname = (manifest.get("jsonl") or {}).get("name") or ""
        if jname:
            sibling = os.path.join(os.path.dirname(path), jname)
            if os.path.exists(sibling) and not os.path.isdir(sibling):
                jsonl_path = sibling

    ok, errors, flip_items = validate_v2(manifest, path, jsonl_path)
    if not ok:
        for err in errors:
            print(f"cf-metrics: validation error — {err}", file=sys.stderr)
        return 1

    if not args.original_dir:
        print("cf-metrics: --original-dir is required", file=sys.stderr)
        return 2
    run_dir = args.run or os.path.join(os.path.dirname(path), "run")
    if not os.path.isdir(run_dir):
        print(f"cf-metrics: run dir not found: {run_dir}", file=sys.stderr)
        return 2
    if not os.path.isdir(args.original_dir):
        print(f"cf-metrics: original dir not found: {args.original_dir}",
              file=sys.stderr)
        return 2

    original = cf_report.load_arm(args.original_dir)
    perturbed = cf_report.load_arm(run_dir)
    verdicts = build_verdicts(flip_items, original, perturbed)
    metrics = compute_metrics(verdicts)
    control = control_summary(args.control_dir,
                              {v["item_id"] for v in verdicts})

    out_dir = args.out_dir or os.path.dirname(os.path.abspath(path))
    os.makedirs(out_dir, exist_ok=True)
    verdicts_path = os.path.join(out_dir, "cf-metrics-v2-verdicts.jsonl")
    with open(verdicts_path, "w", encoding="utf-8") as fh:
        for v in verdicts:
            fh.write(json.dumps(v, ensure_ascii=False, sort_keys=True) + "\n")

    meta = {"manifest": path, "run": run_dir,
            "original_dir": args.original_dir, "model_id": args.model_id}
    report_path = os.path.join(out_dir, "cf-metrics-v2-report.md")
    with open(report_path, "w", encoding="utf-8") as fh:
        fh.write(render_report(metrics, meta, control))

    print(f"wrote {verdicts_path} ({len(verdicts)} verdicts, "
          f"{metrics['n_covered']} covered)")
    print(f"wrote {report_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())