#!/usr/bin/env python3
"""Claim-verification lane (claimverify/0.1): verdict functions, perturbation
algebra, claim generator (issue #3 phase 1, commit B).

Contract: CODEBOOK section 15 (frozen in commit A BEFORE any fixture byte)
and docs/claim-verification-design.md sections 3-5. This module implements
that frozen contract; the fixture manifest, balance report and leakage CI
check are commit C and do not exist yet -- this file emits no data files.

Verdict functions are total over (template, structured form, lane input) and
consume the structured form only; the NL rendering (template-local
serializers) never feeds a verdict. ``not_decidable`` has exactly the three
frozen sources of CODEBOOK section 15.4 (no track row / out-of-universe
reference / CLUB_POLARITY exact tie); every verdict carries its source so the
commit-C balance report can show the per-source split without re-deriving it.

A ``None`` row (division reference absent from the GT stream) is produced
only by the BAD_REF perturbation and yields ``('not_decidable', 'bad_ref')``.

The generator is deterministic: every random choice is driven by
``random.Random(seed XOR crc32(claim_id))`` with a fixed claim id, so the
same row list and seed always produce the same claims. Applicable-but-empty
cells (CODEBOOK section 15.5) are skipped with an explicit reason from
``EMPTY_REASONS``; the reasons are recorded, never silent.
"""
from __future__ import annotations

import random
import zlib
from typing import Any, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Frozen vocabulary (CODEBOOK section 15; do not extend without a version bump)
# ---------------------------------------------------------------------------

TEMPLATES = ("OUTCOME", "CLUB_POLARITY", "CLUB_COUNT", "CLUB_ABSDIFF")

PERTURBATIONS = ("NONE", "FLIP", "CLUB_SWAP", "COUNT_OFF", "CROSS_DIV", "BAD_REF")

#: CODEBOOK section 15.5 applicability matrix, frozen at design time.
#: ``None`` = not applicable (no empty-cell reason needed for these).
APPLICABILITY: Dict[str, Dict[str, Optional[bool]]] = {
    "OUTCOME": {
        "NONE": True, "FLIP": True, "CLUB_SWAP": None,
        "COUNT_OFF": None, "CROSS_DIV": True, "BAD_REF": True,
    },
    "CLUB_POLARITY": {
        "NONE": True, "FLIP": True, "CLUB_SWAP": True,
        "COUNT_OFF": None, "CROSS_DIV": True, "BAD_REF": True,
    },
    "CLUB_COUNT": {
        "NONE": True, "FLIP": None, "CLUB_SWAP": True,
        "COUNT_OFF": True, "CROSS_DIV": True, "BAD_REF": True,
    },
    "CLUB_ABSDIFF": {
        "NONE": True, "FLIP": True, "CLUB_SWAP": True,
        "COUNT_OFF": None, "CROSS_DIV": True, "BAD_REF": True,
    },
}

#: Frozen relation set R for CLUB_ABSDIFF (design section 3; no schematic
#: relations). The tuple order is the deterministic preference order used by
#: the base-form picker and the FLIP search.
RELATIONS = ("ABSTAIN>YES", "ABSTAIN>NO", "ABSTAIN>0")

VERDICTS = ("supported", "refuted", "not_decidable")

#: CODEBOOK section 15.4 -- the exhaustive not_decidable sources.
ND_SOURCES = ("no_track", "bad_ref", "tie")

#: Explicit reasons for applicable-but-empty cells (section 15.5 discipline).
EMPTY_REASONS = ("flip_no_contrast", "single_club", "single_division")

#: COUNT_OFF candidate offsets (design section 5: k from a fixed seeded set).
COUNT_OFFSETS = (1, 2, 3)

DEFAULT_SEED = 20261211

SUPPORTED, REFUTED, NOT_DECIDABLE = "supported", "refuted", "not_decidable"


# ---------------------------------------------------------------------------
# Verdict functions (CODEBOOK section 15.2, extensional)
# ---------------------------------------------------------------------------

def headline_outcome(metric: Dict[str, Any]) -> str:
    """Headline outcome from the API counters: margin_all sign (CODEBOOK 14)."""
    margin = metric["margin_all"]
    if margin == 0:
        return "TIE"
    return "YES" if margin > 0 else "NO"


def _nd(source: str) -> Tuple[str, str]:
    return (NOT_DECIDABLE, source)


def verdict_outcome(
    row: Optional[Dict[str, Any]], claimed: str
) -> Tuple[str, Optional[str]]:
    """OUTCOME: supported iff claimed equals the GT headline outcome.

    Never not_decidable for a present row (the headline counters are always
    in the lane input); a ``None`` row is the BAD_REF out-of-universe case.
    """
    if row is None:
        return _nd("bad_ref")
    if claimed not in ("YES", "NO", "TIE"):
        raise ValueError("OUTCOME claimed must be YES/NO/TIE")
    actual = headline_outcome(row["metric"])
    return ((SUPPORTED, None) if claimed == actual else (REFUTED, None))


def verdict_club_polarity(
    row: Optional[Dict[str, Any]], club: str, claimed: str
) -> Tuple[str, Optional[str]]:
    """CLUB_POLARITY: sign(YES-NO) vs claimed; ties and missing tracks are
    not_decidable per CODEBOOK sections 15.4.3 / 15.4.1."""
    if claimed not in ("yes", "no"):
        raise ValueError("CLUB_POLARITY claimed must be yes/no")
    if row is None:
        return _nd("bad_ref")
    track = row["metric"]["tracks"].get(club)
    if track is None:
        return _nd("no_track")
    if track["yes"] == track["no"]:
        return _nd("tie")
    actual = "yes" if track["yes"] > track["no"] else "no"
    return ((SUPPORTED, None) if claimed == actual else (REFUTED, None))


def verdict_club_count(
    row: Optional[Dict[str, Any]], club: str, claimed_n: int, tolerance: int
) -> Tuple[str, Optional[str]]:
    """CLUB_COUNT: |claimed_n - n_active(club)| <= tolerance.

    A missing track row is not_decidable (section 15.4.1); a present track
    always decides -- the count is in the lane input, never not_decidable.
    """
    if tolerance < 0:
        raise ValueError("CLUB_COUNT tolerance must be >= 0")
    if row is None:
        return _nd("bad_ref")
    track = row["metric"]["tracks"].get(club)
    if track is None:
        return _nd("no_track")
    diff = abs(claimed_n - track["n"])
    return ((SUPPORTED, None) if diff <= tolerance else (REFUTED, None))


def relation_holds(track: Dict[str, Any], relation: str) -> bool:
    """Truth value of a frozen CLUB_ABSDIFF relation against a track tally."""
    if relation == "ABSTAIN>YES":
        return track["abstain"] > track["yes"]
    if relation == "ABSTAIN>NO":
        return track["abstain"] > track["no"]
    if relation == "ABSTAIN>0":
        return track["abstain"] > 0
    raise ValueError("unknown relation: %s" % relation)


def verdict_club_absdiff(
    row: Optional[Dict[str, Any]], club: str, relation: str
) -> Tuple[str, Optional[str]]:
    """CLUB_ABSDIFF: the tally pair satisfies the frozen relation or not."""
    if relation not in RELATIONS:
        raise ValueError("unknown relation: %s" % relation)
    if row is None:
        return _nd("bad_ref")
    track = row["metric"]["tracks"].get(club)
    if track is None:
        return _nd("no_track")
    return ((SUPPORTED, None) if relation_holds(track, relation)
            else (REFUTED, None))


VERDICT_FN = {
    "OUTCOME": verdict_outcome,
    "CLUB_POLARITY": verdict_club_polarity,
    "CLUB_COUNT": verdict_club_count,
    "CLUB_ABSDIFF": verdict_club_absdiff,
}


def verdict_of(row: Optional[Dict[str, Any]], template: str,
               form: Dict[str, Any]) -> Tuple[str, Optional[str]]:
    """Dispatch a structured form to its template verdict function."""
    if template == "OUTCOME":
        return verdict_outcome(row, form["claimed"])
    if template == "CLUB_POLARITY":
        return verdict_club_polarity(row, form["club"], form["claimed"])
    if template == "CLUB_COUNT":
        return verdict_club_count(
            row, form["club"], form["claimed_n"], form["tolerance"])
    if template == "CLUB_ABSDIFF":
        return verdict_club_absdiff(row, form["club"], form["relation"])
    raise ValueError("unknown template: %s" % template)


# ---------------------------------------------------------------------------
# NL serializers (fixed, template-local; never feed a verdict)
# ---------------------------------------------------------------------------

_ABSDIFF_TEXT = {
    "ABSTAIN>YES": "more abstentions than yes votes",
    "ABSTAIN>NO": "more abstentions than no votes",
    "ABSTAIN>0": "at least one abstention",
}


def nl_outcome(form: Dict[str, Any]) -> str:
    return "Division %s ended with outcome %s." % (form["div"], form["claimed"])


def nl_polarity(form: Dict[str, Any]) -> str:
    return "In division %s, club %s voted %s." % (
        form["div"], form["club"], form["claimed"])


def nl_count(form: Dict[str, Any]) -> str:
    return "In division %s, club %s cast %d active votes (tolerance %d)." % (
        form["div"], form["club"], form["claimed_n"], form["tolerance"])


def nl_absdiff(form: Dict[str, Any]) -> str:
    return "In division %s, club %s had %s." % (
        form["div"], form["club"], _ABSDIFF_TEXT[form["relation"]])


NL_FN = {
    "OUTCOME": nl_outcome,
    "CLUB_POLARITY": nl_polarity,
    "CLUB_COUNT": nl_count,
    "CLUB_ABSDIFF": nl_absdiff,
}


# ---------------------------------------------------------------------------
# Perturbation algebra (design section 5; verdict always recomputed)
# ---------------------------------------------------------------------------

def _flip_outcome(claimed: str) -> str:
    """OUTCOME flip: YES<->NO; TIE flips to YES (deterministic convention:
    on a headline tie every non-TIE claim is refuted, so supported claims
    still flip to refuted; the refuted->supported direction holds on
    non-tie rows only -- recorded here, not silently assumed)."""
    return {"YES": "NO", "NO": "YES", "TIE": "YES"}[claimed]


def _flip_absdiff(row: Dict[str, Any], club: str,
                  relation: str) -> Optional[str]:
    """ABSDIFF flip: the first relation (frozen preference order) whose truth
    value differs from the current one, so FLIP inverts the verdict. When the
    tallies make every frozen relation agree with the current one, no
    truth-changing flip exists inside R: the cell is applicable-but-empty
    (reason ``flip_no_contrast``), never silently dropped."""
    track = row["metric"]["tracks"][club]
    current = relation_holds(track, relation)
    for cand in RELATIONS:
        if cand != relation and relation_holds(track, cand) != current:
            return cand
    return None


def base_form(row: Dict[str, Any], template: str) -> Dict[str, Any]:
    """Deterministic true base form for one (row, template).

    The base is supported by construction wherever the template admits it
    (COUNT: exact count, tolerance 0; POLARITY: the track's actual sign;
    ABSDIFF: the first relation the tallies satisfy -- if none holds, the
    first frozen relation is used and the base is honestly refuted).
    """
    metric = row["metric"]
    div = row["id"]
    if template == "OUTCOME":
        return {"div": div, "claimed": headline_outcome(metric)}
    clubs = sorted(metric["tracks"])
    club = clubs[0]
    track = metric["tracks"][club]
    if template == "CLUB_POLARITY":
        claimed = "yes" if track["yes"] > track["no"] else "no"
        return {"div": div, "club": club, "claimed": claimed}
    if template == "CLUB_COUNT":
        return {"div": div, "club": club, "claimed_n": track["n"],
                "tolerance": 0}
    if template == "CLUB_ABSDIFF":
        relation = next(
            (r for r in RELATIONS if relation_holds(track, r)),
            RELATIONS[0])
        return {"div": div, "club": club, "relation": relation}
    raise ValueError("unknown template: %s" % template)


def _swap_club(row: Dict[str, Any], club: str) -> Optional[str]:
    """CLUB_SWAP: the next club (sorted order) from the SAME division's track
    map; None when the division has a single tracked club."""
    clubs = sorted(row["metric"]["tracks"])
    if len(clubs) < 2:
        return None
    return clubs[(clubs.index(club) + 1) % len(clubs)]


def _build_claim(rows: List[Dict[str, Any]], index: int, template: str,
                 perturbation: str, seed: int
                 ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Core of :func:`make_claim`; returns ``(claim, empty_reason)`` with
    exactly one side set, so applicable-but-empty cells carry an explicit
    reason (CODEBOOK section 15.5 discipline)."""
    row = rows[index]
    claim_id = "%s|%s|%s" % (row["id"], template, perturbation)
    rng = random.Random(seed ^ zlib.crc32(claim_id.encode("utf-8")))
    form = dict(base_form(row, template))
    reason = None
    verdict_row: Optional[Dict[str, Any]] = row

    if perturbation == "FLIP":
        if template == "OUTCOME":
            form["claimed"] = _flip_outcome(form["claimed"])
        elif template == "CLUB_POLARITY":
            form["claimed"] = "no" if form["claimed"] == "yes" else "yes"
        elif template == "CLUB_ABSDIFF":
            flipped = _flip_absdiff(row, form["club"], form["relation"])
            if flipped is None:
                reason = "flip_no_contrast"
            else:
                form["relation"] = flipped
    elif perturbation == "CLUB_SWAP":
        swapped = _swap_club(row, form["club"])
        if swapped is None:
            reason = "single_club"
        else:
            form["club"] = swapped
    elif perturbation == "COUNT_OFF":
        n = form["claimed_n"]
        delta = COUNT_OFFSETS[rng.randrange(len(COUNT_OFFSETS))]
        delta = delta if rng.random() < 0.5 else -delta
        new_n = max(0, n + delta)
        if new_n == n:  # n == 0 and the drawn delta was negative
            new_n = n + 1
        form["claimed_n"] = new_n
    elif perturbation == "CROSS_DIV":
        if len(rows) < 2:
            reason = "single_division"
        else:
            span = len(rows) - 1
            j = (index + 1 + rng.randrange(span)) % len(rows)
            other = rows[j]
            form["div"] = other["id"]
            verdict_row = other
    elif perturbation == "BAD_REF":
        # Out-of-universe reference: absent from the GT stream by
        # construction (the '~' separator never occurs in real ids);
        # lane input = empty aggregate + explicit marker (commit C).
        form["div"] = "%s~badref" % row["id"]
        verdict_row = None

    if reason is not None:
        return None, reason

    verdict, nd_source = verdict_of(verdict_row, template, form)
    claim = {
        "claim_id": claim_id,
        "template": template,
        "perturbation": perturbation,
        "seed": seed,
        "form": form,
        "nl": NL_FN[template](form),
        "verdict": verdict,
        "nd_source": nd_source,
    }
    return claim, None


def make_claim(rows: List[Dict[str, Any]], index: int, template: str,
               perturbation: str,
               seed: int = DEFAULT_SEED) -> Optional[Dict[str, Any]]:
    """Build one claim (structured form + NL + recomputed verdict), or None
    for an applicable-but-empty cell. Never inherits a verdict -- the verdict
    is recomputed from the variant form against the variant's row."""
    if not APPLICABILITY[template][perturbation]:
        raise ValueError(
            "perturbation %s not applicable to %s" % (perturbation, template))
    claim, _reason = _build_claim(rows, index, template, perturbation, seed)
    return claim


def generate(rows: List[Dict[str, Any]], seed: int = DEFAULT_SEED,
             max_rows: Optional[int] = None
             ) -> Tuple[List[Dict[str, Any]],
                        List[Tuple[str, Optional[str]]]]:
    """Enumerate every applicable (template, perturbation) cell per row.

    Returns ``(claims, skipped)`` where ``skipped`` carries explicit
    empty-cell reasons. Deterministic given the row list and seed.
    """
    claims: List[Dict[str, Any]] = []
    skipped: List[Tuple[str, Optional[str]]] = []
    for index, row in enumerate(rows[:max_rows] if max_rows else rows):
        for template in TEMPLATES:
            for perturbation in PERTURBATIONS:
                if not APPLICABILITY[template][perturbation]:
                    continue
                claim_id = "%s|%s|%s" % (row["id"], template, perturbation)
                claim, reason = _build_claim(rows, index, template,
                                             perturbation, seed)
                if claim is None:
                    skipped.append((claim_id, reason))
                else:
                    claims.append(claim)
    return claims, skipped
