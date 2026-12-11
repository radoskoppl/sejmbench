"""Unit tests: majority-rule check classification logic (synthetic records).

The audit itself runs on the local official-API dump (git-ignored); these
tests pin the classification semantics on hand-computed records so the
`legal_pass` / divergence flags cannot drift silently.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))), "scripts"))

from majority_rule_check import classify, legal_pass, seed_yes_no  # noqa: E402


def record(votes, yes, no, abstain=0, totalVoted=None, majorityType="SIMPLE_MAJORITY",
           majorityVotes=1, term=3, sitting=1, votingNumber=1):
    n = len(votes)
    return {
        "term": term, "sitting": sitting, "votingNumber": votingNumber,
        "title": "t", "date": "2000-01-01", "kind": "normal",
        "yes": yes, "no": no, "abstain": abstain,
        "present": 0, "notParticipating": 0,
        "totalVoted": totalVoted if totalVoted is not None else yes + no + abstain,
        "majorityType": majorityType, "majorityVotes": majorityVotes,
        "votes": [{"MP": i, "club": c, "vote": v} for i, (c, v) in enumerate(votes)],
    }


def club_votes(pattern):
    """pattern: list of (club, vote) pairs, duplicated to exceed track minimum."""
    out = []
    for club, counts in pattern:
        for vote, k in counts.items():
            out += [(club, vote)] * k
    return out


def test_seed_yes_no_track_minimum():
    # club A: 5 records (track), club B: 2 records (inni, excluded)
    votes = [("A", "YES")] * 4 + [("A", "NO")] + [("B", "YES")] * 2
    assert seed_yes_no([{"club": c, "vote": v} for c, v in votes]) == (4, 1)


def test_legal_pass_simple_is_headline_plurality():
    r = record([], yes=10, no=9, majorityType="SIMPLE_MAJORITY")
    assert legal_pass(r, 0, 0) is True
    r2 = record([], yes=9, no=9, majorityType="SIMPLE_MAJORITY")
    assert legal_pass(r2, 0, 0) is False  # tie is not adoption


def test_legal_pass_threshold_types():
    r = record([], yes=221, no=219, majorityType="ABSOLUTE_MAJORITY", majorityVotes=222)
    assert legal_pass(r, 0, 0) is False  # plurality YES below threshold
    r2 = record([], yes=222, no=100, majorityType="ABSOLUTE_MAJORITY", majorityVotes=222)
    assert legal_pass(r2, 0, 0) is True
    r3 = record([], yes=260, no=100, majorityType="MAJORITY_THREE_FIFTHS",
                majorityVotes=267)
    assert legal_pass(r3, 0, 0) is False


def test_classify_winner_vs_legalpass_divergence():
    # track votes: YES plurality, headline YES, but below absolute threshold
    votes = club_votes([("A", {"YES": 200, "NO": 150}), ("B", {"YES": 21, "NO": 69})])
    r = record(votes, yes=221, no=219, majorityType="ABSOLUTE_MAJORITY",
               majorityVotes=222)
    c = classify(r)
    assert c["seed_winner"] == "yes"
    assert c["headline_winner"] == "yes"
    assert c["legal_pass"] is False
    assert c["winner_vs_legalpass"] is True
    assert c["seed_vs_headline"] is False


def test_classify_seed_vs_headline_inni_tie():
    # tracks 198:201 (seed NO), inni +3 YES -> headline 201:201 tie
    votes = club_votes([("A", {"YES": 150, "NO": 160}), ("B", {"YES": 48, "NO": 41})])
    votes += [("C", "YES")] * 2 + [("D", "YES")]  # inni (<5 records each club)
    r = record(votes, yes=201, no=201)
    c = classify(r)
    assert c["seed_winner"] == "no"
    assert c["headline_winner"] == "tie"
    assert c["seed_vs_headline"] is True
    assert c["legal_pass"] is False  # tie -> not adopted


def test_classify_seed_tie_flag():
    votes = club_votes([("A", {"YES": 100, "NO": 100})])
    r = record(votes, yes=100, no=100)
    c = classify(r)
    assert c["seed_tie"] is True
    assert c["seed_winner"] == "tie"
