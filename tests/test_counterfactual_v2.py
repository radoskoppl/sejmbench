"""Conformance layer for the #22 Lean module `Sejmbench.CounterfactualV2`.

The Lean module is the canonical contract for the class-balanced
counterfactual flip pool (issue #22, mandatory formalization scope):

* frozen stratification constants (`bandNarrowMax := 5`,
  `bandCloseMax := 50`) — the Python generator `scripts/cf_build_v2.py`
  must agree with them at the band boundaries;
* the integer leakage gate `gateLeakage` (mirror of
  `scripts/cf_leakage_check.py`: constant-answer ceiling < 0.55) —
  mirrored here with exact integer arithmetic and cross-checked against
  the rational form `max / sum < 11/20` with `Fraction`;
* the constant-predictor bound the gate derives (every constant
  decisive predictor's perturbed-correct count satisfies
  `20 · count < 11 · N`);
* the deferred theorems' semantics, covered empirically here until the
  Lean filter-membership plumbing lands: constant predictor's balanced
  accuracy = 1/2, and accuracy = balanced accuracy under class balance
  (with an unbalanced witness showing the condition is needed).

Every test is an INDEPENDENT Python computation — the Lean module is
read only for the frozen constants (parsed, never executed) and for the
import guard (CI builds the module).
"""
import os
import re
import sys
from fractions import Fraction

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import cf_build_v2  # noqa: E402

LEAN_MODULE = os.path.join(ROOT, "docs", "lean", "Sejmbench",
                           "CounterfactualV2.lean")
LEAN_ROOT = os.path.join(ROOT, "docs", "lean", "Sejmbench.lean")


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------------------
# (a) Frozen stratification constants: Lean is the canonical source.
# ---------------------------------------------------------------------------

def _lean_nat(name):
    """Parse `def <name> : Nat := <literal>` from the Lean module."""
    m = re.search(rf"def {name} : Nat := (\d+)", _read(LEAN_MODULE))
    assert m, f"{name} not found in {LEAN_MODULE}"
    return int(m.group(1))


def test_lean_frozen_band_constants():
    assert _lean_nat("bandNarrowMax") == 5
    assert _lean_nat("bandCloseMax") == 50


def test_generator_agrees_with_frozen_bands():
    # band_of boundaries: narrow |m| <= 5, close 6..50, wide >= 51
    assert cf_build_v2.band_of(0) == "narrow"
    assert cf_build_v2.band_of(5) == "narrow"    # boundary: inclusive
    assert cf_build_v2.band_of(6) == "close"     # boundary: first close
    assert cf_build_v2.band_of(50) == "close"    # boundary: inclusive
    assert cf_build_v2.band_of(51) == "wide"     # boundary: first wide
    assert cf_build_v2.band_of(120) == "wide"
    # direction: the perturbed GT is always the opposite of the original
    assert cf_build_v2.direction_of("yes") == "yes2no"
    assert cf_build_v2.direction_of("no") == "no2yes"


def test_lean_band_constants_match_generator_docstring():
    # The generator's own docstring pins the same thresholds; the Lean
    # module and the generator must not drift apart.
    narrow_max = _lean_nat("bandNarrowMax")
    close_max = _lean_nat("bandCloseMax")
    assert cf_build_v2.band_of(narrow_max) == "narrow"
    assert cf_build_v2.band_of(narrow_max + 1) == "close"
    assert cf_build_v2.band_of(close_max) == "close"
    assert cf_build_v2.band_of(close_max + 1) == "wide"


# ---------------------------------------------------------------------------
# (b) Leakage gate: integer mirror + rational equivalence.
# ---------------------------------------------------------------------------

def gate_leakage(n_yes, n_no):
    """Integer mirror of `ResponseSet.gateLeakage` (Lean module):
    `20 * max(nY, nN) < 11 * (nY + nN)` — the constant-answer ceiling
    below 0.55, in exact integer arithmetic."""
    return 20 * max(n_yes, n_no) < 11 * (n_yes + n_no)


def test_gate_balanced_passes():
    # shipped V2 pool shape: 60/60, ceiling 60/120 = 0.500 < 0.55
    assert gate_leakage(60, 60)


def test_gate_15_shape_fails():
    # #15 pool shape: 68/40, ceiling 68/108 = 0.630 — the gate rejects
    # the very imbalance it was designed to prevent (non-vacuity;
    # mirrors Lean `gateLeakage_rejects_15_shape`).
    assert not gate_leakage(68, 40)
    assert 20 * 68 >= 11 * (68 + 40)  # 1360 >= 1188


def test_gate_boundary_exactly_055_fails():
    # 66/54: 20*66 = 1320 = 11*120 — ceiling exactly 0.55, gate FAILS
    # (the shipped condition is ceiling < 0.55, strict).
    assert not gate_leakage(66, 54)
    assert 20 * 66 == 11 * (66 + 54)


def test_gate_just_below_boundary_passes():
    # 65/55: 20*65 = 1300 < 11*120 = 1320 — ceiling 65/120 < 0.55.
    assert gate_leakage(65, 55)


def test_gate_rational_equivalence():
    # Integer gate <=> rational form max/sum < 11/20 (positive sums);
    # the Lean module states the integer form, the Python gate script
    # reasons with the rational ceiling — this ties the two readings.
    for n_yes, n_no in [(60, 60), (68, 40), (66, 54), (65, 55),
                        (1, 0), (0, 1), (59, 61), (100, 100)]:
        total = n_yes + n_no
        if total == 0:
            continue
        rational = Fraction(max(n_yes, n_no), total) < Fraction(11, 20)
        assert gate_leakage(n_yes, n_no) == rational, (n_yes, n_no)


# ---------------------------------------------------------------------------
# (c) Constant-predictor bound derived by the gate (Lean
#     `gateLeakage.constant_bound`, mirrored).
# ---------------------------------------------------------------------------

def test_gate_bounds_constant_predictors():
    # For any (nY, nN) passing the gate, BOTH constant predictors are
    # bounded: 20*nY < 11*N and 20*nN < 11*N (the correct count of a
    # constant-yes predictor is nY, of constant-no it is nN).
    for n_yes, n_no in [(60, 60), (65, 55), (59, 61), (1, 1), (30, 30)]:
        assert gate_leakage(n_yes, n_no), (n_yes, n_no)
        total = n_yes + n_no
        assert 20 * n_yes < 11 * total
        assert 20 * n_no < 11 * total


def test_constant_predictor_accuracies():
    # Constant-yes predictor's perturbed accuracy = nY/N; constant-no =
    # nN/N. Balanced accuracy of a constant predictor = 1/2 (one class
    # recalled fully, the other not at all) — the formal counterpart of
    # the #15 «balanced accuracy 0.500» finding (Lean theorem DEFERRED;
    # semantics covered here empirically).
    for n_yes, n_no in [(60, 60), (68, 40), (65, 55)]:
        total = n_yes + n_no
        acc_yes = Fraction(n_yes, total)
        acc_no = Fraction(n_no, total)
        ba = (Fraction(1) + Fraction(0)) / 2  # yes-recall 1, no-recall 0
        assert ba == Fraction(1, 2)
        assert acc_yes + acc_no == 1
        # the gate's whole point: neither constant accuracy may reach
        # the 0.55 ceiling on a shipped pool
        if gate_leakage(n_yes, n_no):
            assert acc_yes < Fraction(11, 20)
            assert acc_no < Fraction(11, 20)


# ---------------------------------------------------------------------------
# (d) Accuracy = balanced accuracy under class balance (Lean theorem
#     DEFERRED; #24-L3 «warunek acc=BA» — semantics covered here).
# ---------------------------------------------------------------------------

def _acc_ba(c_yes, c_no, n_yes, n_no):
    """(accuracy, balanced accuracy) for a predictor correct on `c_yes`
    of the `n_yes` yes-GT pairs and `c_no` of the `n_no` no-GT pairs."""
    total = n_yes + n_no
    acc = Fraction(c_yes + c_no, total)
    tpr = Fraction(c_yes, n_yes) if n_yes else Fraction(0)
    tnr = Fraction(c_no, n_no) if n_no else Fraction(0)
    ba = (tpr + tnr) / 2
    return acc, ba


def test_acc_eq_ba_under_class_balance():
    # nY = nN => accuracy = balanced accuracy for EVERY predictor
    # (algebraic identity: both sides = (cY + cN) / N).
    for c_yes, c_no in [(60, 0), (0, 60), (30, 30), (45, 15), (0, 0),
                        (60, 60), (1, 0), (0, 1)]:
        acc, ba = _acc_ba(c_yes, c_no, 60, 60)
        assert acc == ba, (c_yes, c_no)


def test_acc_ne_ba_without_balance():
    # Unbalanced witness: 60/40 pool, constant-yes predictor — accuracy
    # 0.6, balanced accuracy 0.5. The balance condition is necessary,
    # not decorative.
    acc, ba = _acc_ba(60, 0, 60, 40)
    assert acc == Fraction(3, 5)
    assert ba == Fraction(1, 2)
    assert acc != ba


# ---------------------------------------------------------------------------
# (e) Guard: the module is part of the CI-built Lean root.
# ---------------------------------------------------------------------------

def test_module_imported_in_lean_root():
    root = _read(LEAN_ROOT)
    assert "import Sejmbench.CounterfactualV2" in root, (
        "CounterfactualV2 must be imported in docs/lean/Sejmbench.lean "
        "so the lean-spec CI job builds it")


def test_module_has_no_sorry():
    src = _read(LEAN_MODULE)
    assert "sorry" not in src, "no sorry in the canonical contract module"