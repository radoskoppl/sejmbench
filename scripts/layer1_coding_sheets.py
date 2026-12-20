#!/usr/bin/env python3
"""Blind hand-coding sheets for the layer-1 validation sample (#2).

An agent coder (Mistral Vibe, blind to the classifier) codes the 200 tuning
formulas (docs/layer1-validation-sample.csv) twice with a time gap. This
script generates the two sheets:

  docs/layer1-coding/pass1.csv
  docs/layer1-coding/pass2.csv

Each sheet carries a stable `row_id`, the official `description`, and empty
`bucket` / `notes` columns. The dictionary output is NEVER included (the coding
must be blind to the classifier). `divisions` is deliberately omitted from the
sheets - the label must be judged from the description text alone.

row_id is derived from the description text (sha256 prefix), so it is stable
regardless of row order. Pass 1 and pass 2 are different seeded permutations:
the second pass must not be anchored to the first pass's order.

--check (CI) verifies the committed sheets match regeneration.
"""

import argparse
import csv
import hashlib
import io
import os
import random
import sys
import unicodedata

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)
SAMPLE_PATH = os.path.join(ROOT, "docs", "layer1-validation-sample.csv")
OUT_DIR = os.path.join(ROOT, "docs", "layer1-coding")
PASS_SEEDS = {1: 20261027, 2: 20261028}
HEADER = ["row_id", "description", "bucket", "notes"]


def row_id(description):
    """Stable id for a description string (independent of row order)."""
    key = unicodedata.normalize("NFC", description)
    return "L1-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:10]


def read_sample(path=SAMPLE_PATH):
    with open(path, encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    out = []
    seen = {}
    for r in rows:
        rid = row_id(r["description"])
        if rid in seen:
            raise ValueError(f"row_id collision: {rid} ({r['description']!r} vs {seen[rid]!r})")
        seen[rid] = r["description"]
        out.append({"row_id": rid, "description": r["description"]})
    return out


def sheet_text(rows, pass_no):
    """Deterministic CSV text for one pass (seeded permutation, blank codes)."""
    ordered = list(rows)
    random.Random(PASS_SEEDS[pass_no]).shuffle(ordered)
    buf = io.StringIO(newline="")
    w = csv.writer(buf)
    w.writerow(HEADER)
    for r in ordered:
        w.writerow([r["row_id"], r["description"], "", ""])
    return buf.getvalue()


def paths(out_dir=OUT_DIR):
    return {p: os.path.join(out_dir, f"pass{p}.csv") for p in PASS_SEEDS}


def sheet_structure_ok(committed, expected_blank):
    """True when a committed sheet matches the regenerated blank sheet on the
    fixed structure: header, row order and the `row_id` / `description`
    columns. The hand-coded `bucket` and `notes` cells are free (their label
    set is validated by layer1_agreement.py)."""
    got = list(csv.reader(committed.splitlines()))
    exp = list(csv.reader(expected_blank.splitlines()))
    if not got or got[0] != exp[0]:
        return False
    if len(got) != len(exp):
        return False
    for g, e in zip(got[1:], exp[1:]):
        if len(g) != len(HEADER) or g[:2] != e[:2]:
            return False
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true",
                    help="compare committed sheets with regeneration")
    args = ap.parse_args()

    rows = read_sample()
    texts = {p: sheet_text(rows, p) for p in PASS_SEEDS}
    files = paths()

    if args.check:
        drift = []
        for p, path in files.items():
            if not os.path.exists(path):
                drift.append(f"{os.path.relpath(path, ROOT)}: missing")
                continue
            committed = open(path, encoding="utf-8", newline="").read()
            if committed != texts[p] and not sheet_structure_ok(committed, texts[p]):
                drift.append(f"{os.path.relpath(path, ROOT)}: drift")
        if drift:
            print("DRIFT: " + "; ".join(drift))
            raise SystemExit(1)
        print(f"OK coding sheets match the sample ({len(rows)} rows, {len(files)} passes)")
        raise SystemExit(0)

    os.makedirs(OUT_DIR, exist_ok=True)
    for p, path in files.items():
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(texts[p])
        print(f"wrote {os.path.relpath(path, ROOT)} ({len(rows)} rows, seed {PASS_SEEDS[p]})")


if __name__ == "__main__":
    main()
