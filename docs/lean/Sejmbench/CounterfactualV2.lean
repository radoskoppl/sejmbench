import Sejmbench.FlipPair
import Sejmbench.EvaluationMetrics

/-!
# CounterfactualV2 (issue #22 — mandatory formalization scope)

Pool-level contract for the class-balanced counterfactual flip pool, on top
of the pair-level layers (`FlipPair`: flip-pair validity; `EvaluationMetrics`:
metrics over `ModelResponsePair`s). Design decisions fixed here:

* **Frozen stratification constants (L4 of #24: thresholds frozen ONCE).**
  The margin-band thresholds live in this module and nowhere else in Lean;
  the Python generator (`scripts/cf_build_v2.py`) must agree with them —
  enforced by `tests/test_counterfactual_v2.py`, which parses this file and
  checks `band_of` / `direction_of` at the boundaries. This is the
  "responsibility table" of #24 L4 made executable: contract definition =
  this module, generator = `cf_build_v2.py`, GT = `seed_rule.py`,
  manifest validation = `cf_leakage_check.py` + CI.
* **Class balance is a property of the POOL, stated over `ResponseSet`.**
  The perturbed-GT counts (`pertYesNum` / `pertNoNum`) partition the pool
  (theorem `pert_partition`), so `classBalanced` is a single equation, and
  the leakage gate is integer arithmetic — no rationals in the core module
  (the rational equivalence `max/sum < 11/20` is checked in the Python
  conformance layer with `Fraction`).
* **The gate bounds CONSTANT predictors, in integers.** `gateLeakage` is
  the shipped-pool condition of `cf_leakage_check.py` (ceiling < 0.55);
  the theorem `gateLeakage.constant_bound` derives that every constant
  decisive predictor's perturbed-correct count satisfies
  `20 · count < 11 · N` — the gate is not a comment about a float, it is
  a hypothesis with a consequence. Non-vacuity: the #15 pool shape
  (68/40) fails the gate (`20·68 = 1360 ≥ 11·108 = 1188`, theorem
  `gateLeakage_rejects_15_shape`), so the gate rejects the very pool it
  was designed to prevent; the balanced shape passes
  (`gateLeakage_accepts_balanced`).
* **Responsiveness counters are disjoint**: strict responsiveness and
  incidental correctness cannot fire on the same pair (opposite
  conditions on `originalCorrect`), so their counts sum to at most `N`
  (theorem `strict_plus_incidental_le_N`).
* **DEFERRED (recorded, not silent)**: the constant-predictor theorems
  («all perturbed answers yes ⇒ balanced perturbed accuracy = 1/2», the
  formal counterpart of the #15 «balanced accuracy 0.500» finding) and
  «class balance ⇒ perturbed accuracy = balanced accuracy» (the #24-L3
  «warunek acc=BA») need the filter-membership plumbing of
  `balancedPerturbedAccuracy` unfolded against class counts; they are
  deferred to the next iteration, and the Python conformance layer
  covers their semantics empirically in the meantime.
-/

namespace Sejmbench

/-! ## Frozen stratification constants (L4 — frozen once, in this module) -/

/-- Upper bound (inclusive) of the NARROW margin band: `|margin| ≤ 5`.
Frozen here once; `scripts/cf_build_v2.py` must agree (conformance test). -/
def bandNarrowMax : Nat := 5

/-- Upper bound (inclusive) of the CLOSE margin band: `6 ≤ |margin| ≤ 50`.
Frozen here once; `scripts/cf_build_v2.py` must agree (conformance test). -/
def bandCloseMax : Nat := 50

/-- The three seed-margin bands of the #22 stratification. -/
inductive Band where
  | narrow
  | close
  | wide

/-- Band of an absolute seed margin, from the frozen constants. -/
def bandOf (absMargin : Nat) : Band :=
  if absMargin ≤ bandNarrowMax then Band.narrow
  else if absMargin ≤ bandCloseMax then Band.close
  else Band.wide

theorem bandOf_narrow (h : absMargin ≤ bandNarrowMax) :
    bandOf absMargin = Band.narrow := by
  simp [bandOf, h]

theorem bandOf_close (h1 : ¬ absMargin ≤ bandNarrowMax)
    (h2 : absMargin ≤ bandCloseMax) :
    bandOf absMargin = Band.close := by
  simp [bandOf, h1, h2]

theorem bandOf_wide (h1 : ¬ absMargin ≤ bandNarrowMax)
    (h2 : ¬ absMargin ≤ bandCloseMax) :
    bandOf absMargin = Band.wide := by
  simp [bandOf, h1, h2]

/-! ## Pool-level class balance (perturbed-GT distribution) -/

/-- Is the pair's perturbed GT `yes`? (The #22 balance is on the PERTURBED
GT — a constant-answer predictor must not be able to win on it.) -/
def ModelResponsePair.pertGTIsYes : ModelResponsePair → Bool
  | r => match r.perturbedGT with
    | .yes => true
    | .no => false

/-- Is the pair's perturbed GT `no`? -/
def ModelResponsePair.pertGTIsNo : ModelResponsePair → Bool
  | r => match r.perturbedGT with
    | .no => true
    | .yes => false

/-- Flip direction `yes2no`: the ORIGINAL GT was `yes` (so the perturbed
GT is `no` — the reversal invariant of `ReversalPair`). -/
def ModelResponsePair.origGTIsYes : ModelResponsePair → Bool
  | r => match r.originalGT with
    | .yes => true
    | .no => false

/-- Flip direction `no2yes`: the ORIGINAL GT was `no`. -/
def ModelResponsePair.origGTIsNo : ModelResponsePair → Bool
  | r => match r.originalGT with
    | .no => true
    | .yes => false

/-- Number of pairs whose perturbed GT is `yes`. -/
def ResponseSet.pertYesNum (rs : ResponseSet) : Nat :=
  countPairs rs ModelResponsePair.pertGTIsYes

/-- Number of pairs whose perturbed GT is `no`. -/
def ResponseSet.pertNoNum (rs : ResponseSet) : Nat :=
  countPairs rs ModelResponsePair.pertGTIsNo

/-- Number of pairs in the `yes2no` direction (original GT `yes`). -/
def ResponseSet.dirYes2NoNum (rs : ResponseSet) : Nat :=
  countPairs rs ModelResponsePair.origGTIsYes

/-- Number of pairs in the `no2yes` direction (original GT `no`). -/
def ResponseSet.dirNo2YesNum (rs : ResponseSet) : Nat :=
  countPairs rs ModelResponsePair.origGTIsNo

/-- Pointwise: `pertGTIsNo r = !pertGTIsYes r` (case split on `Winner`). -/
theorem pertGTIsNo_eq_not (r : ModelResponsePair) :
    r.pertGTIsNo = !r.pertGTIsYes := by
  show (match r.perturbedGT with | .no => true | .yes => false)
      = !(match r.perturbedGT with | .yes => true | .no => false)
  cases r.perturbedGT with
  | yes => rfl
  | no => rfl

/-- Pointwise: `origGTIsNo r = !origGTIsYes r`. -/
theorem origGTIsNo_eq_not (r : ModelResponsePair) :
    r.origGTIsNo = !r.origGTIsYes := by
  show (match r.originalGT with | .no => true | .yes => false)
      = !(match r.originalGT with | .yes => true | .no => false)
  cases r.originalGT with
  | yes => rfl
  | no => rfl

/-- **Partition**: every pair's perturbed GT is exactly one of the two
classes, so the class counts sum to `N`. -/
theorem pert_partition (rs : ResponseSet) :
    rs.pertYesNum + rs.pertNoNum = rs.N := by
  -- Step 1: pertGTIsNo = !pertGTIsYes pointwise
  have h_not (r : ModelResponsePair) :
      r.pertGTIsNo = !r.pertGTIsYes := pertGTIsNo_eq_not r
  -- Step 2: filter partition (same induction pattern as Pool.filter_complement)
  have h_comp : (rs.filter ModelResponsePair.pertGTIsYes).length
      + (rs.filter (fun x => !ModelResponsePair.pertGTIsYes x)).length = rs.length := by
    induction rs with
    | nil => simp
    | cons a rest ih =>
        by_cases h : ModelResponsePair.pertGTIsYes a = true
        · have h1 : (List.filter ModelResponsePair.pertGTIsYes (a :: rest)).length
              = (List.filter ModelResponsePair.pertGTIsYes rest).length + 1 := by
            rw [List.filter_cons_of_pos h, List.length_cons]
          have h2 : (List.filter (fun x => !ModelResponsePair.pertGTIsYes x) (a :: rest)).length
              = (List.filter (fun x => !ModelResponsePair.pertGTIsYes x) rest).length := by
            rw [List.filter_cons_of_neg
              (p := fun x => !ModelResponsePair.pertGTIsYes x) (by simp [h])]
          rw [h1, h2]
          simp only [List.length_cons]
          omega
        · have h3 : (List.filter ModelResponsePair.pertGTIsYes (a :: rest)).length
              = (List.filter ModelResponsePair.pertGTIsYes rest).length := by
            rw [List.filter_cons_of_neg h]
          have h4 : (!ModelResponsePair.pertGTIsYes a) = true := by simp [h]
          have h5 : (List.filter (fun x => !ModelResponsePair.pertGTIsYes x) (a :: rest)).length
              = (List.filter (fun x => !ModelResponsePair.pertGTIsYes x) rest).length + 1 := by
            rw [List.filter_cons_of_pos
              (p := fun x => !ModelResponsePair.pertGTIsYes x) h4, List.length_cons]
          rw [h3, h5]
          simp only [List.length_cons]
          omega
  -- Step 3: rewrite the complement filter using h_not (pointwise, via filter_congr)
  have h_rewrite : (rs.filter (fun x => !ModelResponsePair.pertGTIsYes x)).length
      = (rs.filter ModelResponsePair.pertGTIsNo).length :=
    congrArg List.length
      (List.filter_congr (fun x _ => (h_not x).symm))
  -- Step 4: assemble
  unfold ResponseSet.pertYesNum ResponseSet.pertNoNum ResponseSet.N
  rw [h_rewrite] at h_comp
  exact h_comp

/-- **Class balance**: the perturbed-GT distribution is 50/50 (the #22
condition «perturbed GT 60 yes / 60 no» in its general form). -/
def ResponseSet.classBalanced (rs : ResponseSet) : Prop :=
  rs.pertYesNum = rs.pertNoNum

/-! ## Leakage gate (integer arithmetic; mirror of cf_leakage_check.py) -/

/-- **The leakage gate**: a constant-answer predictor must not reach the
0.55 ceiling on the shipped pool's perturbed-GT distribution. Integer
form: `20 · max(nY, nN) < 11 · (nY + nN)` (equivalent to
`max / (nY + nN) < 11/20 = 0.55` for positive denominators; the rational
equivalence is checked in the Python conformance layer with `Fraction`). -/
def ResponseSet.gateLeakage (rs : ResponseSet) : Prop :=
  20 * max rs.pertYesNum rs.pertNoNum < 11 * (rs.pertYesNum + rs.pertNoNum)

/-- The gate is stated with the partition denominator: equivalent form
with `N` (uses `pert_partition`). -/
theorem ResponseSet.gateLeakage_iff_N (rs : ResponseSet) :
    rs.gateLeakage ↔ 20 * max rs.pertYesNum rs.pertNoNum < 11 * rs.N := by
  constructor
  · intro h
    unfold ResponseSet.gateLeakage at h
    rw [pert_partition rs] at h
    exact h
  · intro h
    unfold ResponseSet.gateLeakage
    rw [← pert_partition rs] at h
    exact h

/-- A constant predictor `c` is correct on a pair iff the pair's
perturbed GT equals `c`'s committed answer. Non-decisive `c` (abstain /
refusal / unresolvable) is correct on no pair — but the gate theorem
below only quantifies over decisive `c`. -/
def ModelResponsePair.constCorrect (c : ModelAnswer) : ModelResponsePair → Bool
  | r => match r.perturbedGT, c with
    | .yes, .yes => true
    | .no, .no => true
    | _, _ => false

/-- Pointwise: for `c = yes`, `constCorrect` is exactly `pertGTIsYes`. -/
theorem constCorrect_yes_eq (r : ModelResponsePair) :
    r.constCorrect ModelAnswer.yes = r.pertGTIsYes := by
  show (match r.perturbedGT, ModelAnswer.yes with
        | .yes, .yes => true | .no, .no => true | _, _ => false)
      = (match r.perturbedGT with | .yes => true | .no => false)
  cases r.perturbedGT with
  | yes => rfl
  | no => rfl

/-- Pointwise: for `c = no`, `constCorrect` is exactly `pertGTIsNo`. -/
theorem constCorrect_no_eq (r : ModelResponsePair) :
    r.constCorrect ModelAnswer.no = r.pertGTIsNo := by
  show (match r.perturbedGT, ModelAnswer.no with
        | .yes, .yes => true | .no, .no => true | _, _ => false)
      = (match r.perturbedGT with | .no => true | .yes => false)
  cases r.perturbedGT with
  | yes => rfl
  | no => rfl

/-- Count identity: the constant-yes predictor's correct count is
`pertYesNum` (filter_congr + pointwise equality). -/
theorem countPairs_constCorrect_yes (rs : ResponseSet) :
    countPairs rs (ModelResponsePair.constCorrect ModelAnswer.yes)
      = rs.pertYesNum := by
  unfold ResponseSet.pertYesNum countPairs
  apply congrArg List.length
  apply List.filter_congr
  intro r _
  exact constCorrect_yes_eq r

/-- Count identity: the constant-no predictor's correct count is
`pertNoNum`. -/
theorem countPairs_constCorrect_no (rs : ResponseSet) :
    countPairs rs (ModelResponsePair.constCorrect ModelAnswer.no)
      = rs.pertNoNum := by
  unfold ResponseSet.pertNoNum countPairs
  apply congrArg List.length
  apply List.filter_congr
  intro r _
  exact constCorrect_no_eq r

/-- **The gate bounds constant predictors.** If the gate holds, then for
any constant decisive answer `c`, the number of pairs where `c` is correct
about the perturbed division satisfies `20 · count < 11 · N`: a constant
predictor's perturbed accuracy is below the 0.55 ceiling. (The constant
predictor's correctness on a pair is exactly «the pair's perturbed GT
equals `c`», so the count is one of the two class counts, hence at most
`max`.) -/
theorem ResponseSet.gateLeakage.constant_bound (rs : ResponseSet)
    (c : ModelAnswer) (hc : c.decisive = true)
    (hgate : rs.gateLeakage) :
    20 * countPairs rs (ModelResponsePair.constCorrect c) < 11 * rs.N := by
  -- decisive c is yes or no (abstain/refusal/unresolvable have decisive = false)
  have hcases : c = ModelAnswer.yes ∨ c = ModelAnswer.no := by
    cases c with
    | yes => exact Or.inl rfl
    | no => exact Or.inr rfl
    | abstain => simp [ModelAnswer.decisive] at hc
    | refusal => simp [ModelAnswer.decisive] at hc
    | unresolvable => simp [ModelAnswer.decisive] at hc
  -- gate in the N-form
  have hgateN : 20 * max rs.pertYesNum rs.pertNoNum < 11 * rs.N :=
    (ResponseSet.gateLeakage_iff_N rs).mp hgate
  rcases hcases with rfl | rfl
  · -- c = yes: count = pertYesNum ≤ max
    have h1 : countPairs rs (ModelResponsePair.constCorrect ModelAnswer.yes)
        = rs.pertYesNum := countPairs_constCorrect_yes rs
    rw [h1]
    have hle : rs.pertYesNum ≤ max rs.pertYesNum rs.pertNoNum :=
      Nat.le_max_left _ _
    have h2 : 20 * rs.pertYesNum ≤ 20 * max rs.pertYesNum rs.pertNoNum :=
      Nat.mul_le_mul_left 20 hle
    omega
  · -- c = no: count = pertNoNum ≤ max
    have h1 : countPairs rs (ModelResponsePair.constCorrect ModelAnswer.no)
        = rs.pertNoNum := countPairs_constCorrect_no rs
    rw [h1]
    have hle : rs.pertNoNum ≤ max rs.pertYesNum rs.pertNoNum :=
      Nat.le_max_right _ _
    have h2 : 20 * rs.pertNoNum ≤ 20 * max rs.pertYesNum rs.pertNoNum :=
      Nat.mul_le_mul_left 20 hle
    omega

/-- **Non-vacuity of the gate**: the #15 pool shape (68 `yes` / 40 `no`
perturbed GT, ceiling 0.630) FAILS the gate — `20·68 = 1360 ≥ 11·108 =
1188`. The gate rejects the very imbalance it was designed to prevent. -/
theorem gateLeakage_rejects_15_shape :
    ¬ (20 * max 68 40 < 11 * (68 + 40)) := by
  decide

/-- The balanced shape PASSES the gate: `20·60 = 1200 < 11·120 = 1320`. -/
theorem gateLeakage_accepts_balanced :
    20 * max 60 60 < 11 * (60 + 60) := by
  decide

/-! ## Responsiveness counters are disjoint

Strict responsiveness (`originalCorrect && perturbedCorrect`) and
incidental correctness (`!originalCorrect && perturbedCorrect`) impose
opposite conditions on `originalCorrect`, so no pair fires both — their
counts sum to at most `N`. (The constant-predictor theorems —
«all perturbed answers yes ⇒ balanced perturbed accuracy = 1/2» and
«class balance ⇒ perturbed accuracy = balanced accuracy», cross-
multiplied forms — are DEFERRED to the next iteration: both need the
filter-membership plumbing of `balancedPerturbedAccuracy` unfolded
against class counts; the Python conformance layer covers their
semantics empirically in the meantime. Recorded here so the deferral
is explicit, not silent.) -/

/-- Pointwise disjointness: no pair satisfies both responsiveness
predicates. -/
theorem strict_incidental_disjoint (r : ModelResponsePair) :
    !(ModelResponsePair.strictlyResponsive r
      && ModelResponsePair.incidentallyCorrect r) = true := by
  show !((r.originalCorrect && r.perturbedCorrect)
      && (!r.originalCorrect && r.perturbedCorrect)) = true
  have h1 : ∀ o p : Bool, !((o && p) && (!o && p)) = true := by
    intro o p; cases o <;> cases p <;> decide
  exact h1 _ _

/-- For pointwise-disjoint predicates, the sum of the two counts is at
most the count of their disjunction. -/
theorem countPairs_disjoint_le (l : List ModelResponsePair)
    (f g : ModelResponsePair → Bool)
    (h : ∀ r, !(f r && g r) = true) :
    (l.filter f).length + (l.filter g).length
      ≤ (l.filter (fun r => f r || g r)).length := by
  induction l with
  | nil => simp
  | cons a rest ih =>
      have ha : !(f a && g a) = true := h a
      by_cases hf : f a = true
      · have hng : ¬ g a = true := by
          intro hga
          have h2 := ha
          rw [hf, hga] at h2
          simp at h2
        have hor : (fun r => f r || g r) a = true := by simp [hf]
        have e3 : List.filter (fun r => f r || g r) (a :: rest)
            = a :: List.filter (fun r => f r || g r) rest :=
          List.filter_cons_of_pos hor
        rw [List.filter_cons_of_pos hf, List.filter_cons_of_neg hng, e3,
            List.length_cons, List.length_cons]
        have h2 := ih
        omega
      · rw [List.filter_cons_of_neg hf]
        by_cases hg : g a = true
        · have hor : (fun r => f r || g r) a = true := by simp [hg]
          have e3 : List.filter (fun r => f r || g r) (a :: rest)
              = a :: List.filter (fun r => f r || g r) rest :=
            List.filter_cons_of_pos hor
          rw [List.filter_cons_of_pos hg, e3, List.length_cons,
              List.length_cons]
          have h2 := ih
          omega
        · have hor : ¬ (fun r => f r || g r) a = true := by
            intro hor
            have hff : f a = false := Bool.of_not_eq_true hf
            have hgg : g a = false := Bool.of_not_eq_true hg
            simp [hff, hgg] at hor
          have e3 : List.filter (fun r => f r || g r) (a :: rest)
              = List.filter (fun r => f r || g r) rest :=
            List.filter_cons_of_neg hor
          rw [List.filter_cons_of_neg hg, e3]
          exact ih

/-- **Responsiveness counters are disjoint**: strict responsiveness and
incidental correctness cannot fire on the same pair, so their counts sum
to at most `N` (the filter-or bound plus `List.length_filter_le`). -/
theorem ResponseSet.strict_plus_incidental_le_N (rs : ResponseSet) :
    rs.strictNum + rs.incidentalNum ≤ rs.N := by
  unfold ResponseSet.strictNum ResponseSet.incidentalNum countPairs
    ResponseSet.N
  have h1 := countPairs_disjoint_le rs ModelResponsePair.strictlyResponsive
    ModelResponsePair.incidentallyCorrect strict_incidental_disjoint
  have h2 := List.length_filter_le
    (fun r => ModelResponsePair.strictlyResponsive r
      || ModelResponsePair.incidentallyCorrect r) rs
  omega

end Sejmbench