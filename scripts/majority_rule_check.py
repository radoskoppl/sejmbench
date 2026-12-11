#!/usr/bin/env python3
"""Majority-rule check (issue #2, scope item 8).

Verifies the seed-rule winner logic (seed_rule.py conventions) against the
applicable majority rule recorded by the official Sejm API per division
(`majorityType` + `majorityVotes` fields of the voting detail endpoint).

The check is an AUDIT, not a metric change: the seed rule (CODEBOOK section 3)
is a scorer convention; this script quantifies where the legal outcome
(a motion is adopted only if the official threshold is met) differs from the
plurality conventions, so the caveat is documented with numbers instead of
prose. See docs/majority-rule-check.md for the frozen run and findings.

Input: a local dump of official voting-detail records, layout
`<dump-dir>/term*/sitting*/v*.json(.gz)` — the same schema as the Sejm API
detail endpoint (`term, sitting, votingNumber, votes[{club,vote}], yes, no,
abstain, totalVoted, majorityType, majorityVotes`). The repo dump
(`dump/sejm-votings/`) is git-ignored and regenerable from
https://api.sejm.gov.pl/sejm/term{term}/votings/{sitting}/{voting}.

Usage:
    python3 scripts/majority_rule_check.py [--dump-dir DIR] [--json]

Exit code 0 always (audit report; assertions live in the test suite).
"""
from __future__ import annotations

import argparse
import collections
import glob
import gzip
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from seed_rule import MIN_TRACK_RECORDS  # noqa: E402

# Observed threshold semantics of the official `majorityVotes` field, term3
# dump (see docs/majority-rule-check.md): SIMPLE -> NO+1 (ex post), the
# qualified/absolute types carry the ex-ante threshold on votes cast
# (ABSOLUTE) or a statutory constant (STATUTORY = 231).
THRESHOLD_RULES = {
    "SIMPLE_MAJORITY": "ex post: NO + 1",
    "ABSOLUTE_MAJORITY": "floor(totalVoted / 2) + 1",
    "MAJORITY_TWO_THIRDS": "ceil(2/3 * totalVoted)",
    "MAJORITY_THREE_FIFTHS": "ceil(3/5 * totalVoted)",
    "STATUTORY_MAJORITY": "statutory constant (460/2 + 1 = 231)",
}


def seed_yes_no(votes: list[dict]) -> tuple[int, int]:
    """Seed-rule YES/NO over club tracks (>= MIN_TRACK_RECORDS records)."""
    per_club: dict[str, collections.Counter] = {}
    for v in votes:
        per_club.setdefault(v["club"], collections.Counter())[v["vote"]] += 1
    yes = no = 0
    for t in per_club.values():
        if sum(t.values()) >= MIN_TRACK_RECORDS:
            yes += t["YES"]
            no += t["NO"]
    return yes, no


def legal_pass(rec: dict, seed_yes: int, seed_no: int) -> bool:
    """Legal adoption under the official majority rule of the record.

    SIMPLE: more YES than NO among votes cast (Konstytucja art. 120) — the
    seed YES/NO comparison is an acceptable proxy here except that it is
    restricted to club tracks; the headline counters are authoritative.
    Qualified/absolute: YES must reach the official `majorityVotes` threshold.
    """
    mt = rec["majorityType"]
    if mt == "SIMPLE_MAJORITY":
        return rec["yes"] > rec["no"]
    return rec["yes"] >= rec["majorityVotes"]


def classify(rec: dict) -> dict:
    sy, sn = seed_yes_no(rec["votes"])
    seed_winner = "yes" if sy > sn else ("no" if sn > sy else "tie")
    headline_winner = "yes" if rec["yes"] > rec["no"] else (
        "no" if rec["no"] > rec["yes"] else "tie")
    lp = legal_pass(rec, sy, sn)
    return {
        "id": f"term{rec['term']}-s{rec['sitting']}-v{rec['votingNumber']}",
        "majorityType": rec["majorityType"],
        "majorityVotes": rec["majorityVotes"],
        "seed_yes_no": [sy, sn],
        "seed_winner": seed_winner,
        "headline_yes_no": [rec["yes"], rec["no"]],
        "headline_winner": headline_winner,
        "legal_pass": lp,
        # divergence flags
        "seed_vs_headline": seed_winner != headline_winner,
        # plurality winner but the legal threshold not met (or vice versa)
        "winner_vs_legalpass": (seed_winner == "yes") != lp,
        "seed_tie": sy == sn,
    }


def load_records(dump_dir: str) -> list:
    recs = []
    for pat in ("term*/sitting*/v*.json", "term*/sitting*/v*.json.gz"):
        for path in sorted(glob.glob(os.path.join(dump_dir, pat))):
            op = gzip.open if path.endswith(".gz") else open
            with op(path, "rt", encoding="utf-8") as h:
                recs.append(json.load(h))
    return recs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dump-dir", default=os.path.join(
        os.path.dirname(__file__), "..", "dump", "sejm-votings", "raw"))
    ap.add_argument("--json", action="store_true", help="emit full JSON")
    args = ap.parse_args()

    recs = load_records(args.dump_dir)
    if not recs:
        print(f"no records under {args.dump_dir}", file=sys.stderr)
        return 1

    cls = [classify(r) for r in recs]
    by_type = collections.Counter(c["majorityType"] for c in cls)
    n = len(cls)
    # verify the observed threshold formulas on this snapshot
    formula_ok = collections.Counter()
    formula_n = collections.Counter()
    for r in recs:
        mt, mv = r["majorityType"], r["majorityVotes"]
        formula_n[mt] += 1
        if mt == "SIMPLE_MAJORITY" and mv == r["no"] + 1:
            formula_ok[mt] += 1
        elif mt == "ABSOLUTE_MAJORITY" and mv == r["totalVoted"] // 2 + 1:
            formula_ok[mt] += 1
        elif mt == "MAJORITY_TWO_THIRDS" and mv == -(2 * r["totalVoted"] // -3):
            formula_ok[mt] += 1
        elif mt == "MAJORITY_THREE_FIFTHS" and mv == -(3 * r["totalVoted"] // -5):
            formula_ok[mt] += 1
        elif mt == "STATUTORY_MAJORITY" and mv == 231:
            formula_ok[mt] += 1
    summary = {
        "records": n,
        "terms": sorted({r["term"] for r in recs}),
        "majorityType_counts": dict(by_type),
        "threshold_rules": {k: THRESHOLD_RULES[k] for k in sorted(by_type)},
        "seed_vs_headline_diff": sum(c["seed_vs_headline"] for c in cls),
        "seed_tie": sum(c["seed_tie"] for c in cls),
        "winner_vs_legalpass_diff": sum(c["winner_vs_legalpass"] for c in cls),
        "winner_vs_legalpass_by_type": dict(collections.Counter(
            c["majorityType"] for c in cls if c["winner_vs_legalpass"])),
        "threshold_formula_matches": {k: [formula_ok[k], formula_n[k]]
                                      for k in sorted(formula_n)},
        "divergent_examples": [
            {k: c[k] for k in ("id", "majorityType", "majorityVotes",
                               "seed_yes_no", "headline_yes_no", "legal_pass")}
            for c in cls if c["winner_vs_legalpass"] or c["seed_vs_headline"]
        ],
    }
    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        print(f"records: {n}  terms: {summary['terms']}")
        for k, v in sorted(summary["majorityType_counts"].items()):
            print(f"  {k}: {v}  ({THRESHOLD_RULES[k]})")
        print(f"seed winner != headline winner: {summary['seed_vs_headline_diff']}")
        print(f"seed ties: {summary['seed_tie']}")
        print(f"seed yes-winner but legally not adopted: "
              f"{summary['winner_vs_legalpass_diff']} {summary['winner_vs_legalpass_by_type']}")
        print("threshold formula matches:",
              {k: f"{v[0]}/{v[1]}" for k, v in summary["threshold_formula_matches"].items()})
        for e in summary["divergent_examples"]:
            print("  ", e)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
