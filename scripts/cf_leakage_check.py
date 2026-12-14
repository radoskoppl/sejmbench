#!/usr/bin/env python3
"""Leakage GATE for the counterfactual track (hard gate since issue #22).

Issue #15 required evidence that the perturbation alone does not trivially
predict the verdict; its spike kept the criterion un-ticked because on the
#15 pool a constant-`za` predictor scores 68/108 = 0.630 (the pool's
perturbed-GT composition, not input reliance). Issue #22 upgrades this
script from a report to a HARD GATE on the shipped pool:

  GATE  a constant-answer predictor must NOT reach >= 0.55 on the
        perturbed-GT distribution of the flip arm. Exit 1 otherwise.
        (The #15 pool shape — 68/40 — fails this gate BY DESIGN: that pool
        is kept as the negative/diagnostic result, never shipped as a
        positive-claim pool.)

  VALIDATION (any failure -> exit 1):
    - manifest missing / unparseable / empty items;
    - duplicate item_ids;
    - an item missing gt_original or gt_perturbed (or a winner outside
      {yes, no});
    - when a JSONL is available (explicit --jsonl, or the sibling file
      named by manifest["jsonl"]["name"]): sha256 mismatch against
      manifest["jsonl"]["sha256"], row-count mismatch, or the manifest's
      item ids and the JSONL's division ids differ;
    - manifest["perturbed_gt_balance"] disagrees with the balance
      recomputed from the items (class-count mismatch).

Exit codes: 0 = pass, 1 = gate violation or validation failure,
2 = usage. (Same convention as scripts/claim_leakage_check.py.)

The reorder / club-label-pseudonymization arms have unchanged GT by
construction — the perturbation carries no answer signal there; the gate
applies to the flip arm only.

Usage:
  python3 scripts/cf_leakage_check.py MANIFEST [--jsonl PATH]
  # MANIFEST: e.g. ~/cf-dump-v2/manifest-cf-v2.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import Counter

#: Frozen gate threshold (issue #22): a constant-answer predictor must not
#: reach this share of the flip arm's perturbed GT.
CEILING = 0.55


def _fail(msg: str) -> int:
    print(f"cf-leakage GATE: FAIL — {msg}", file=sys.stderr)
    return 1


def _validate(manifest, path: str, jsonl_path: str | None):
    """Return (ok, errors, flip_items)."""
    errors = []
    items = manifest.get("items")
    if not isinstance(items, list) or not items:
        return False, ["manifest has no items"], []

    seen = set()
    flip_items = []
    for e in items:
        iid = e.get("item_id")
        if iid is None:
            errors.append(f"item without item_id: {e!r:.80}")
            continue
        if iid in seen:
            errors.append(f"duplicate item_id: {iid}")
        seen.add(iid)
        for field in ("gt_original", "gt_perturbed"):
            gt = e.get(field)
            if not isinstance(gt, dict) or gt.get("winner") not in ("yes", "no"):
                errors.append(f"{iid}: missing or invalid {field}.winner")
        if e.get("perturbation") == "flip":
            flip_items.append(e)

    if not flip_items:
        errors.append("manifest has no flip items — nothing to gate")

    # class-count balance recomputed from the items must match the manifest
    recomputed = dict(Counter(e["gt_perturbed"]["winner"] for e in flip_items
                              if isinstance(e.get("gt_perturbed"), dict)
                              and e["gt_perturbed"].get("winner") in ("yes", "no")))
    declared = manifest.get("perturbed_gt_balance")
    if declared is not None and dict(declared) != recomputed:
        errors.append(f"perturbed_gt_balance mismatch: declared {dict(declared)} "
                      f"vs recomputed {recomputed}")

    # JSONL cross-validation (sha256 / rows / id coverage)
    if jsonl_path is not None:
        if not os.path.exists(jsonl_path):
            errors.append(f"jsonl not found: {jsonl_path}")
        elif os.path.isdir(jsonl_path):
            errors.append(f"jsonl path is a directory: {jsonl_path}")
        else:
            raw = open(jsonl_path, "rb").read()
            sha = hashlib.sha256(raw).hexdigest()
            jsec = manifest.get("jsonl") or {}
            if jsec.get("sha256") is not None and jsec["sha256"] != sha:
                errors.append(f"jsonl sha256 mismatch: manifest {jsec['sha256']} "
                              f"vs file {sha}")
            rows = [json.loads(l) for l in raw.decode("utf-8").splitlines() if l.strip()]
            if jsec.get("rows") is not None and jsec["rows"] != len(rows):
                errors.append(f"jsonl rows mismatch: manifest {jsec['rows']} "
                              f"vs file {len(rows)}")
            jsonl_ids = {f"term{r['term']}-s{r['sitting']}-v{r['votingNumber']}"
                         for r in rows}
            if jsonl_ids != seen:
                errors.append("manifest item ids and jsonl division ids differ "
                              f"(manifest-only: {len(seen - jsonl_ids)}, "
                              f"jsonl-only: {len(jsonl_ids - seen)})")

    return (not errors), errors, flip_items


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manifest", help="path to manifest-cf-v2.json (or #15 manifest-cf.json)")
    ap.add_argument("--jsonl", default=None,
                    help="path to the divisions JSONL; defaults to the sibling "
                         "file named by manifest[\"jsonl\"][\"name\"] when it exists")
    args = ap.parse_args(argv)

    path = args.manifest
    if not os.path.exists(path):
        return _fail(f"manifest not found at {path}")
    try:
        manifest = json.load(open(path, encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return _fail(f"manifest unparseable: {exc}")

    jsonl_path = args.jsonl
    if jsonl_path is None:
        jname = (manifest.get("jsonl") or {}).get("name") or ""
        if jname:
            sibling = os.path.join(os.path.dirname(path), jname)
            if os.path.exists(sibling):
                jsonl_path = sibling

    ok, errors, flip_items = _validate(manifest, path, jsonl_path)
    if not ok:
        for err in errors:
            print(f"cf-leakage GATE: validation error — {err}", file=sys.stderr)
        return 1

    n = len(flip_items)
    cnt = Counter(e["gt_perturbed"]["winner"] for e in flip_items)
    modal, mc = cnt.most_common(1)[0]
    ceiling = mc / n
    print("cf-leakage GATE (issue #22): constant-answer ceiling on the flip arm")
    print(f"  flip: n={n}; perturbed-GT distribution {dict(cnt)}; "
          f"constant '{modal}' ceiling = {mc}/{n} = {ceiling:.3f} "
          f"(threshold < {CEILING})")
    orig = Counter(e["gt_original"]["winner"] for e in flip_items)
    print(f"  original-GT distribution {dict(orig)} — the flip direction is "
          f"data-driven (winner-dependent), not fixed")
    if jsonl_path:
        print(f"  jsonl cross-validation: {jsonl_path} (sha256/rows/ids OK)")
    if ceiling >= CEILING:
        return _fail(f"constant-answer predictor reaches {ceiling:.3f} >= "
                     f"{CEILING} on the shipped pool — the perturbation alone "
                     f"trivially predicts the verdict")
    print("cf-leakage GATE: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())