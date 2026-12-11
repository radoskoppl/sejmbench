"""Unit + property tests: claim-verification lane (claimverify/0.1, commit B).

Verdict functions, applicability matrix and the generator are pinned against
CODEBOOK section 15 (frozen in commit A) and the design note sections 3-5.
Property tests run the generator against a seeded sample of the real GT rows
(``docs/population/gt-full.jsonl.gz``): the verdict of every generated claim
must be reproducible by a direct verdict-function call on the claim's own
structured form (never inherited), FLIP must invert supported/refuted where
a truth-changing flip exists, and the generator must be deterministic.

Conformance to the frozen section 15.2 verdict semantics rests on the
hand-written branch tests (``test_verdict_*``), not on the recompute
property: the property reuses the same verdict functions that produced the
claims, so a semantics drift would pass it unnoticed.

No fixtures are shipped in commit B; these tests synthesize their rows.
"""

import gzip
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import claim_verify as cv  # noqa: E402

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def track(yes, no, abstain=0):
    """A GT track tally (lowercase keys, ``n`` = active votes)."""
    return {"yes": yes, "no": no, "abstain": abstain,
            "n": yes + no + abstain}


def row(did="term10-s1-v1", margin_all=10, tracks=None):
    return {"id": did,
            "metric": {"margin_all": margin_all, "tracks": tracks or {}}}


# ---------------------------------------------------------------------------
# Verdict functions: every branch, on synthetic rows
# ---------------------------------------------------------------------------

def test_headline_outcome_sign():
    assert cv.headline_outcome({"margin_all": 10}) == "YES"
    assert cv.headline_outcome({"margin_all": -3}) == "NO"
    assert cv.headline_outcome({"margin_all": 0}) == "TIE"


def test_verdict_outcome_branches():
    r = row(margin_all=10)
    assert cv.verdict_outcome(r, "YES") == ("supported", None)
    assert cv.verdict_outcome(r, "NO") == ("refuted", None)
    tie = row(margin_all=0)
    assert cv.verdict_outcome(tie, "TIE") == ("supported", None)
    assert cv.verdict_outcome(tie, "YES") == ("refuted", None)
    # missing row == BAD_REF out-of-universe: not_decidable, source bad_ref
    assert cv.verdict_outcome(None, "YES") == ("not_decidable", "bad_ref")


def test_verdict_outcome_rejects_bad_claimed():
    try:
        cv.verdict_outcome(row(), "yes")  # lowercase is not in the enum
        raise AssertionError("expected ValueError")
    except ValueError:
        pass


def test_verdict_polarity_branches():
    r = row(tracks={"KO": track(100, 50), "PS": track(0, 0)})
    assert cv.verdict_club_polarity(r, "KO", "yes") == ("supported", None)
    assert cv.verdict_club_polarity(r, "KO", "no") == ("refuted", None)
    # exact tie in the track: neither polarity supported (section 15.4.3)
    assert cv.verdict_club_polarity(r, "PS", "yes") == ("not_decidable", "tie")
    assert cv.verdict_club_polarity(r, "PS", "no") == ("not_decidable", "tie")
    # club below the track-record threshold: no row (section 15.4.1)
    assert cv.verdict_club_polarity(r, "MN", "yes") == (
        "not_decidable", "no_track")
    assert cv.verdict_club_polarity(None, "KO", "yes") == (
        "not_decidable", "bad_ref")


def test_verdict_count_branches():
    r = row(tracks={"KO": track(100, 50, 7)})
    assert cv.verdict_club_count(r, "KO", 157, 0) == ("supported", None)
    assert cv.verdict_club_count(r, "KO", 155, 2) == ("supported", None)
    assert cv.verdict_club_count(r, "KO", 154, 2) == ("refuted", None)
    assert cv.verdict_club_count(r, "MN", 5, 0) == (
        "not_decidable", "no_track")
    assert cv.verdict_club_count(r, "KO", 157, 0) == ("supported", None)
    # count on a present track never lands in not_decidable: bounds hold
    assert cv.verdict_club_count(r, "KO", 10 ** 6, 0) == ("refuted", None)


def test_verdict_count_rejects_negative_tolerance():
    try:
        cv.verdict_club_count(row(tracks={"KO": track(1, 0)}), "KO", 1, -1)
        raise AssertionError("expected ValueError")
    except ValueError:
        pass


def test_verdict_absdiff_branches():
    r = row(tracks={"A": track(10, 10, 20), "B": track(20, 5, 3),
                    "C": track(5, 5, 0)})
    # ABSTAIN>YES: 20>10 true; ABSTAIN>NO: 20>10 true; ABSTAIN>0 true
    assert cv.verdict_club_absdiff(r, "A", "ABSTAIN>YES") == ("supported", None)
    # B: 3>20 false, 3>5 false, 3>0 true
    assert cv.verdict_club_absdiff(r, "B", "ABSTAIN>NO") == ("refuted", None)
    assert cv.verdict_club_absdiff(r, "B", "ABSTAIN>0") == ("supported", None)
    # C: abstain 0 -> all three relations false
    for rel in cv.RELATIONS:
        assert cv.verdict_club_absdiff(r, "C", rel) == ("refuted", None)
    assert cv.verdict_club_absdiff(r, "MN", "ABSTAIN>0") == (
        "not_decidable", "no_track")


def test_relation_holds_rejects_unknown_relation():
    try:
        cv.relation_holds(track(1, 1), "YES>ABSTAIN")
        raise AssertionError("expected ValueError")
    except ValueError:
        pass


# ---------------------------------------------------------------------------
# Frozen structures: applicability matrix exactly as CODEBOOK section 15.5
# ---------------------------------------------------------------------------

def test_applicability_matrix_matches_freeze():
    expected = {
        "OUTCOME": {"NONE": True, "FLIP": True, "CLUB_SWAP": None,
                    "COUNT_OFF": None, "CROSS_DIV": True, "BAD_REF": True},
        "CLUB_POLARITY": {"NONE": True, "FLIP": True, "CLUB_SWAP": True,
                          "COUNT_OFF": None, "CROSS_DIV": True,
                          "BAD_REF": True},
        "CLUB_COUNT": {"NONE": True, "FLIP": None, "CLUB_SWAP": True,
                       "COUNT_OFF": True, "CROSS_DIV": True, "BAD_REF": True},
        "CLUB_ABSDIFF": {"NONE": True, "FLIP": True, "CLUB_SWAP": True,
                         "COUNT_OFF": None, "CROSS_DIV": True, "BAD_REF": True},
    }
    assert cv.APPLICABILITY == expected
    assert list(cv.APPLICABILITY) == list(cv.TEMPLATES)
    for template, cells in cv.APPLICABILITY.items():
        assert list(cells) == list(cv.PERTURBATIONS)


def test_nd_sources_frozen():
    assert cv.ND_SOURCES == ("no_track", "bad_ref", "tie")
    assert cv.EMPTY_REASONS == ("flip_no_contrast", "single_club",
                                "single_division")


# ---------------------------------------------------------------------------
# NL serializers: deterministic, derived from the structured form only
# ---------------------------------------------------------------------------

def test_nl_serializers_deterministic_and_field_bearing():
    forms = {
        "OUTCOME": {"div": "d1", "claimed": "YES"},
        "CLUB_POLARITY": {"div": "d1", "club": "KO", "claimed": "no"},
        "CLUB_COUNT": {"div": "d1", "club": "KO", "claimed_n": 12,
                       "tolerance": 3},
        "CLUB_ABSDIFF": {"div": "d1", "club": "KO",
                         "relation": "ABSTAIN>YES"},
    }
    for template, form in forms.items():
        once = cv.NL_FN[template](form)
        again = cv.NL_FN[template](dict(form))
        assert once == again
        assert "d1" in once
    assert "KO" in cv.NL_FN["CLUB_POLARITY"](forms["CLUB_POLARITY"])
    assert "12" in cv.NL_FN["CLUB_COUNT"](forms["CLUB_COUNT"])
    assert "ABSTAIN" not in cv.NL_FN["CLUB_ABSDIFF"](forms["CLUB_ABSDIFF"])


# ---------------------------------------------------------------------------
# Generator: determinism, recompute-property, FLIP inversion, skip reasons
# ---------------------------------------------------------------------------

def _sample_gt_rows(n=250, seed=7):
    path = os.path.join(REPO_ROOT, "docs", "population", "gt-full.jsonl.gz")
    if not os.path.exists(path):
        return []
    with gzip.open(path, "rt") as fh:
        rows = [json.loads(line) for line in fh]
    rng = random.Random(seed)
    return [rows[i] for i in sorted(rng.sample(range(len(rows)), n))]


def _recheck(rows_by_id, claim):
    """Independent recompute: verdict from the claim's own form, with the
    row looked up by the form's div (BAD_REF forms are absent by design)."""
    div = claim["form"]["div"]
    row = rows_by_id.get(div)
    verdict, source = cv.verdict_of(row, claim["template"], claim["form"])
    return verdict, source


def test_generator_deterministic_and_recomputed():
    rows = _sample_gt_rows() or [row("d%d" % i, margin_all=i % 3 - 1,
                                     tracks={"KO": track(i, i + 1),
                                             "PS": track(2, 2)})
                                for i in range(30)]
    claims_a, skipped_a = cv.generate(rows, seed=123)
    claims_b, skipped_b = cv.generate(rows, seed=123)
    assert claims_a == claims_b
    assert skipped_a == skipped_b
    assert claims_a, "generator produced no claims"

    rows_by_id = {r["id"]: r for r in rows}
    seen_cells = set()
    for claim in claims_a:
        assert claim["verdict"] in cv.VERDICTS
        assert claim["nd_source"] is None or claim["nd_source"] \
            in cv.ND_SOURCES
        assert (claim["verdict"] == "not_decidable") \
            == (claim["nd_source"] is not None)
        # verdict recomputed from the variant form, never inherited
        verdict, source = _recheck(rows_by_id, claim)
        assert (verdict, source) == (claim["verdict"], claim["nd_source"])
        seen_cells.add((claim["template"], claim["perturbation"]))
    # every applicable (template, perturbation) cell is represented
    for template in cv.TEMPLATES:
        for perturbation, applicable in cv.APPLICABILITY[template].items():
            if applicable:
                assert (template, perturbation) in seen_cells


def test_flip_inverts_supported_and_refuted():
    rows = _sample_gt_rows() or []
    if not rows:
        return
    claims, _skipped = cv.generate(rows, seed=5)
    # regroup: base id -> {perturbation: claim}
    grouped = {}
    for claim in claims:
        base = claim["claim_id"].rsplit("|", 1)[0]
        grouped.setdefault(base, {})[claim["perturbation"]] = claim
    checked = 0
    for base, cells in grouped.items():
        none_claim = cells.get("NONE")
        flip_claim = cells.get("FLIP")
        if not none_claim or not flip_claim:
            continue  # applicable-but-empty flip (recorded in skipped)
        if none_claim["verdict"] == "supported":
            assert flip_claim["verdict"] == "refuted", base
            checked += 1
        elif none_claim["verdict"] == "refuted":
            # inversion refuted->supported holds where the flip is
            # truth-changing by construction (ABSDIFF contrast; non-tier
            # OUTCOME / POLARITY); TIE-headline OUTCOME rows stay refuted
            if flip_claim["verdict"] == "supported":
                checked += 1
        # not_decidable bases (structural tie) carry no inversion promise
    assert checked > 0


def test_flip_empty_cells_carry_reason():
    # base club = sorted-first ('A'); abstain 0 => every frozen relation
    # false => no truth-changing contrast inside R => FLIP cell empty
    rows = [row("d1", 5, {"A": track(3, 1, 0), "B": track(1, 1, 1)}),
            row("d2", -5, {"A": track(3, 1, 2), "B": track(2, 2, 4)})]
    claims, skipped = cv.generate(rows, seed=1)
    ids = {c["claim_id"] for c in claims}
    assert skipped, "expected some applicable-but-empty cells"
    reasons = dict(skipped)
    for claim_id, why in skipped:
        assert why in cv.EMPTY_REASONS
        template, pert = claim_id.split("|")[1:]
        assert cv.APPLICABILITY[template][pert]
        assert claim_id not in ids
    assert reasons.get("d1|CLUB_ABSDIFF|FLIP") == "flip_no_contrast"
    # the FLIP cell on a base WITH contrast is present and inverts:
    # d2 base club 'A' (yes3/no1/abstain2): base relation ABSTAIN>NO (true,
    # supported) flips to ABSTAIN>YES (false, refuted); club is kept
    flips = [c for c in claims if c["claim_id"] == "d2|CLUB_ABSDIFF|FLIP"]
    assert flips and flips[0]["form"]["club"] == "A"
    assert flips[0]["form"]["relation"] == "ABSTAIN>YES"
    assert flips[0]["verdict"] == "refuted"


def test_single_club_swap_and_single_division_cross():
    solo = [row("s1", 1, {"ONLY": track(2, 1, 0)}),
            row("s2", -1, {"ONLY": track(1, 2, 3)})]
    claims, skipped = cv.generate(solo, seed=1)
    reasons = dict(skipped)
    assert reasons.get("s1|CLUB_POLARITY|CLUB_SWAP") == "single_club"
    assert reasons.get("s1|CLUB_COUNT|CLUB_SWAP") == "single_club"
    assert reasons.get("s1|CLUB_ABSDIFF|CLUB_SWAP") == "single_club"
    # two rows: CROSS_DIV is representable, no single_division skips
    assert not [1 for cid, why in skipped if why == "single_division"]
    cross = [c for c in claims if c["perturbation"] == "CROSS_DIV"]
    assert cross and all(c["form"]["div"] in ("s1", "s2") for c in cross)
    # one row only: every CROSS_DIV cell empty (single_division); A has
    # abstain 0, so its ABSDIFF FLIP is also empty (no contrast in R)
    alone = [row("x1", 1, {"A": track(1, 0), "B": track(0, 1)})]
    _, skipped1 = cv.generate(alone, seed=1)
    reasons1 = dict(skipped1)
    for template in cv.TEMPLATES:
        if cv.APPLICABILITY[template]["CROSS_DIV"]:
            assert reasons1["x1|%s|CROSS_DIV" % template] == "single_division"
    assert set(reasons1.values()) <= {"single_division", "flip_no_contrast"}


def test_club_swap_stays_within_division():
    rows = _sample_gt_rows() or []
    if not rows:
        return
    claims, _ = cv.generate(rows, seed=11)
    rows_by_id = {r["id"]: r for r in rows}
    for claim in claims:
        if claim["perturbation"] != "CLUB_SWAP":
            continue
        source_row = rows_by_id.get(claim["form"]["div"])
        assert source_row is not None  # CLUB_SWAP keeps the home division
        assert claim["form"]["club"] in source_row["metric"]["tracks"]


def test_count_off_changes_the_count():
    rows = [row("d1", 5, {"KO": track(30, 20, 5)})]
    claims, _ = cv.generate(rows, seed=2)
    base = [c for c in claims
            if c["claim_id"] == "d1|CLUB_COUNT|NONE"][0]
    offs = [c for c in claims if c["template"] == "CLUB_COUNT"
            and c["perturbation"] == "COUNT_OFF"]
    assert offs, "COUNT_OFF cell empty on a populated row"
    for claim in offs:
        assert claim["form"]["claimed_n"] != base["form"]["claimed_n"]
        assert claim["verdict"] == "refuted"  # tolerance 0, count changed


def test_bad_ref_marker_absent_from_real_ids():
    rows = _sample_gt_rows(50) or [row("d1", 1, {"KO": track(1, 0)})]
    ids = {r["id"] for r in rows}
    claims, _ = cv.generate(rows, seed=3)
    for claim in claims:
        if claim["perturbation"] == "BAD_REF":
            assert claim["form"]["div"].endswith("~badref")
            assert claim["form"]["div"] not in ids
            assert claim["verdict"] == "not_decidable"
            assert claim["nd_source"] == "bad_ref"


def test_make_claim_rejects_inapplicable_cell():
    try:
        cv.make_claim([row()], 0, "OUTCOME", "CLUB_SWAP")
        raise AssertionError("expected ValueError")
    except ValueError:
        pass
