#!/usr/bin/env python3
"""Agreement metrics for the layer-1 hand-coded validation sample (#2).

Inputs:
  docs/layer1-coding/pass1.csv, pass2.csv  - agent coding (Mistral Vibe),
      two passes with a time gap (see docs/layer1-coding/INSTRUCTIONS.md)
  docs/layer1-validation-sample.csv        - the row universe (200 tuning rows)
  layer1_dictionary.json + layer1_classify.py - deterministic code labels

Allowed labels: the dictionary rule buckets plus the fallback (`unspecified`).
A blank `bucket` cell means "not coded yet"; an unknown non-empty label is an
error (never silently accepted). Rows are joined across passes by `row_id`
(see layer1_coding_sheets.py).

Metrics are computed over the rows coded in BOTH passes. Until every row is
coded in both passes the status is `pending_hand_coding` (the zero state is
committed as docs/layer1-agreement-metrics.json and CI-diffed with --check).
After coding: `python scripts/layer1_agreement.py --write` then rerun the
agreement --strict.

Agent coding (Mistral Vibe) is not independent validation - it is an
agent-vs-rules self-audit of the dictionary rules against a second reading
of the same official strings.
"""

import argparse
import csv
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, _HERE)

from layer1_classify import classify, load_dictionary  # noqa: E402

SAMPLE_PATH = os.path.join(ROOT, "docs", "layer1-validation-sample.csv")
SHEET_PATHS = {
    1: os.path.join(ROOT, "docs", "layer1-coding", "pass1.csv"),
    2: os.path.join(ROOT, "docs", "layer1-coding", "pass2.csv"),
}
METRICS_PATH = os.path.join(ROOT, "docs", "layer1-agreement-metrics.json")


def allowed_buckets(dictionary):
    return sorted({r["bucket"] for r in dictionary["rules"]} | {dictionary["fallback"]})


def read_sample(path=None):
    path = path or SAMPLE_PATH
    with open(path, encoding="utf-8", newline="") as fh:
        return {r["description"]: r for r in csv.DictReader(fh)}


def read_sheet(path, expected_ids, allowed):
    """Read one coding sheet -> {row_id: bucket or None}. Validates the header,
    the row-id universe, and the label set (unknown label = ValueError)."""
    with open(path, encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames or "row_id" not in reader.fieldnames or "bucket" not in reader.fieldnames:
            raise ValueError(f"{path}: missing row_id/bucket columns")
        out = {}
        for r in reader:
            rid = (r.get("row_id") or "").strip()
            if rid in out:
                raise ValueError(f"{path}: duplicate row_id {rid}")
            label = (r.get("bucket") or "").strip()
            if label and label not in allowed:
                raise ValueError(f"{path}: row {rid}: unknown bucket {label!r}")
            out[rid] = label or None
    if set(out) != set(expected_ids):
        missing = sorted(set(expected_ids) - set(out))
        extra = sorted(set(out) - set(expected_ids))
        raise ValueError(f"{path}: row_id set mismatch (missing {missing[:5]}, extra {extra[:5]})")
    return out


def cohen_kappa(a, b):
    """Cohen's kappa for two equal-length label lists (None when n == 0)."""
    n = len(a)
    if n == 0:
        return None
    agree = sum(1 for x, y in zip(a, b) if x == y)
    po = agree / n
    labels = sorted(set(a) | set(b))
    pe = sum(((a.count(l) + b.count(l)) / (2 * n)) ** 2 for l in labels)
    if pe >= 1.0:
        return 1.0
    return round((po - pe) / (1 - pe), 4)


def compare(left, right):
    """Agreement between two {row_id: label-or-None} maps over rows coded in both."""
    ids = sorted(k for k in left if left[k] is not None and right.get(k) is not None)
    n = len(ids)
    if n == 0:
        return None
    a = [left[i] for i in ids]
    b = [right[i] for i in ids]
    agree = [i for i in ids if left[i] == right[i]]
    disagree = [i for i in ids if left[i] != right[i]]
    return {
        "n": n,
        "agreement_count": len(agree),
        "agreement_rate": round(len(agree) / n, 4),
        "cohen_kappa": cohen_kappa(a, b),
        "disagreement_ids": disagree,
    }


def compute():
    d = load_dictionary()
    allowed = allowed_buckets(d)
    sample = read_sample()
    from layer1_coding_sheets import row_id as make_row_id  # same id scheme as the sheets
    rows = {make_row_id(desc): {"description": desc} for desc in sample}
    ids = sorted(rows)

    sheets = {p: read_sheet(path, ids, allowed) for p, path in SHEET_PATHS.items()}
    code = {rid: classify(rows[rid]["description"], d) for rid in ids}

    coded = {p: sum(1 for v in sheets[p].values() if v is not None) for p in sheets}
    both = sum(1 for r in ids if sheets[1][r] is not None and sheets[2][r] is not None)
    status = "complete" if both == len(ids) else "pending_hand_coding"

    def annotate(dis):
        if dis is None:
            return None
        out = dict(dis)
        out["disagreements"] = [
            {
                "row_id": rid,
                "description": rows[rid]["description"],
                "pass1": sheets[1][rid],
                "pass2": sheets[2][rid],
                "code": code[rid],
            }
            for rid in dis["disagreement_ids"]
        ]
        del out["disagreement_ids"]
        return out

    pass_pair = annotate(compare(sheets[1], sheets[2]))

    def code_vs(p):
        ids_both = sorted(r for r in ids if sheets[p][r] is not None)
        if not ids_both:
            return None
        a = [code[r] for r in ids_both]
        b = [sheets[p][r] for r in ids_both]
        dis = [r for r in ids_both if code[r] != sheets[p][r]]
        return {
            "n": len(ids_both),
            "agreement_count": len(ids_both) - len(dis),
            "agreement_rate": round((len(ids_both) - len(dis)) / len(ids_both), 4),
            "cohen_kappa": cohen_kappa(a, b),
            "disagreement_ids": dis,
            "disagreements": [
                {"row_id": r, "description": rows[r]["description"],
                 "code": code[r], "hand": sheets[p][r]}
                for r in dis
            ],
        }

    return {
        "status": status,
        "dictionary_version": d["version"],
        "allowed_buckets": allowed,
        "rows_total": len(ids),
        "coded_pass1": coded[1],
        "coded_pass2": coded[2],
        "coded_both": both,
        "pass1_vs_pass2": pass_pair,
        "code_vs_pass1": code_vs(1),
        "code_vs_pass2": code_vs(2),
    }


def dump(metrics):
    return json.dumps(metrics, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def markdown(metrics):
    """Paste-ready markdown block for docs/layer1-agreement-report.md."""
    L = []
    m = metrics
    L.append(f"Status: **{m['status']}** - coded pass1 {m['coded_pass1']}/{m['rows_total']}, "
             f"pass2 {m['coded_pass2']}/{m['rows_total']}, both {m['coded_both']}/{m['rows_total']}.")
    L.append("")
    L.append("| comparison | n | agreement | rate | Cohen's kappa |")
    L.append("|---|---|---|---|---|")
    for name, key in [("pass1 vs pass2", "pass1_vs_pass2"),
                      ("code vs pass1", "code_vs_pass1"),
                      ("code vs pass2", "code_vs_pass2")]:
        c = m[key]
        if c is None:
            L.append(f"| {name} | 0 | - | - | - |")
        else:
            L.append(f"| {name} | {c['n']} | {c['agreement_count']} | {c['agreement_rate']:.3f} | {c['cohen_kappa']} |")
    if m["pass1_vs_pass2"] and m["pass1_vs_pass2"]["disagreements"]:
        L.append("")
        L.append("Pass1/pass2 disagreements (adjudicate in the report):")
        L.append("")
        L.append("| row_id | pass1 | pass2 | code | description |")
        L.append("|---|---|---|---|---|")
        for x in m["pass1_vs_pass2"]["disagreements"]:
            L.append(f"| {x['row_id']} | {x['pass1']} | {x['pass2']} | {x['code']} | {x['description']} |")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="write docs/layer1-agreement-metrics.json")
    ap.add_argument("--check", action="store_true", help="compare committed metrics JSON with recomputation")
    ap.add_argument("--strict", action="store_true", help="fail unless every row is coded in both passes")
    ap.add_argument("--markdown", action="store_true", help="print the paste-ready markdown block")
    args = ap.parse_args()

    try:
        m = compute()
    except ValueError as exc:
        print(f"INVALID coding sheets: {exc}", file=sys.stderr)
        raise SystemExit(2)

    if args.check:
        committed = open(METRICS_PATH, encoding="utf-8").read()
        if committed == dump(m):
            print(f"OK layer1-agreement-metrics.json matches sheets (status={m['status']})")
            raise SystemExit(0)
        print("DRIFT: docs/layer1-agreement-metrics.json does not match recomputation")
        raise SystemExit(1)

    if args.write:
        with open(METRICS_PATH, "w", encoding="utf-8") as fh:
            fh.write(dump(m))
        print(f"wrote {os.path.relpath(METRICS_PATH, ROOT)} (status={m['status']})")
    if args.markdown:
        sys.stdout.write(markdown(m))
    else:
        sys.stdout.write(dump(m))
    if args.strict and m["status"] != "complete":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
