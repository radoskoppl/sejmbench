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
* **DEFERRED theorems RESOLVED (issue #27)**: the constant-predictor
  theorem (`constant_predictor_BA_half`: all perturbed answers yes +
  both classes non-empty ⇒ balanced perturbed accuracy = 1/2,
  cross-multiplied `r.num * 2 = r.den` — the formal counterpart of the
  #15 «balanced accuracy 0.500» finding) and `acc_eq_BA_under_balance`
  (class balance + `N ≠ 0` ⇒ perturbed accuracy = balanced perturbed
  accuracy, cross-multiplied `a.num * b.den = b.num * a.den` — the
  #24-L3 «warunek acc=BA») are proved in the section
  «Constant-predictor and balance theorems (issue #27)» below. Key
  mechanic: the if-reduction of `balancedPerturbedAccuracy` goes
  through `erw` (elastic rewrite, default transparency) — plain `rw`
  fails because the rewrite motive does not unify at instances
  transparency (`ResponseSet` is semireducible; `countPairs` applied to
  a List-typed filter argument does not reduce to the `ResponseSet`
  form; the goal itself is well-typed).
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
counts sum to at most `N`. (The constant-predictor and acc=BA theorems
were deferred here until issue #27; they are now proved in the section
«Constant-predictor and balance theorems (issue #27)» below.) -/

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

/-! ## Constant-predictor and balance theorems (issue #27)

The two theorems deferred in the module docstring, now resolved:

* `constant_predictor_BA_half` — a constant-yes predictor on a pool with
  both perturbed classes non-empty has balanced perturbed accuracy
  exactly 1/2 (cross-multiplied `r.num * 2 = r.den`): the formal
  counterpart of the #15 «balanced accuracy 0.500» finding.
* `acc_eq_BA_under_balance` — under class balance with `N ≠ 0`,
  perturbed accuracy and balanced perturbed accuracy are equal as
  fractions (cross-multiplied `a.num * b.den = b.num * a.den`): the
  #24-L3 «warunek acc=BA».

Mechanic worth recording: the if-reduction of
`balancedPerturbedAccuracy` (its per-class `if …length = 0 then none`)
must go through `erw` (elastic rewrite), not `rw` — after
`simp only [ResponseSet.balancedPerturbedAccuracy]`, plain `rw` cannot
unify the rewrite motive at instances transparency: `ResponseSet` is a
semireducible def and `countPairs` applied to a List-typed filter
argument does not reduce to the `ResponseSet` form (the goal itself is
well-typed). `erw` matches at default transparency. The membership
instance below lets the theorems quantify `∀ r ∈ rs` directly over
`ResponseSet`.

The cross-multiplied forms (no rationals in the core module) keep the
module consistent with the existing design decision; the rational
equivalence is checked in the Python conformance layer.
-/

-- Membership instance (probe_mem4 verified): ResponseSet is a def-alias for
-- List ModelResponsePair, but TC synthesis does not unfold the alias.
-- Scoped: must not leak globally (and must not clash with List.instMembership
-- if ResponseSet ever becomes an abbrev).
scoped instance : Membership ModelResponsePair ResponseSet := List.instMembership


/-- Partition identity for an arbitrary predicate on a List: count over the whole
list = sum over the two perturbed-GT class filters. -/
theorem countPairs_partition_list (l : List ModelResponsePair) (f : ModelResponsePair → Bool) :
    (l.filter f).length = ((l.filter ModelResponsePair.pertGTIsYes).filter f).length
                      + ((l.filter ModelResponsePair.pertGTIsNo).filter f).length := by
  induction l with
  | nil => simp
  | cons a rest ih =>
    by_cases hy : ModelResponsePair.pertGTIsYes a = true
    · -- a is in the yes class: pertGTIsNo a = false
      have hn : ModelResponsePair.pertGTIsNo a = false := by
        have e : ModelResponsePair.pertGTIsNo a = !ModelResponsePair.pertGTIsYes a :=
          pertGTIsNo_eq_not a
        rw [e]
        simp [hy]
      have hn' : ¬ModelResponsePair.pertGTIsNo a = true := by
        rw [hn]
        decide
      by_cases hf : f a = true
      · -- f a = true: a enters all three f-filters
        have e1 : List.filter ModelResponsePair.pertGTIsYes (a :: rest)
            = a :: List.filter ModelResponsePair.pertGTIsYes rest :=
          List.filter_cons_of_pos hy
        have e2 : List.filter ModelResponsePair.pertGTIsNo (a :: rest)
            = List.filter ModelResponsePair.pertGTIsNo rest :=
          List.filter_cons_of_neg hn'
        have e3 : List.filter f (a :: rest) = a :: List.filter f rest :=
          List.filter_cons_of_pos hf
        have e4 : List.filter f (a :: List.filter ModelResponsePair.pertGTIsYes rest)
            = a :: List.filter f (List.filter ModelResponsePair.pertGTIsYes rest) :=
          List.filter_cons_of_pos hf
        rw [e1, e2, e3, e4]
        simp only [List.length_cons] at ih ⊢
        omega
      · -- f a = false: goal is exactly ih (no cons survives any filter)
        have e1 : List.filter ModelResponsePair.pertGTIsYes (a :: rest)
            = a :: List.filter ModelResponsePair.pertGTIsYes rest :=
          List.filter_cons_of_pos hy
        have e2 : List.filter ModelResponsePair.pertGTIsNo (a :: rest)
            = List.filter ModelResponsePair.pertGTIsNo rest :=
          List.filter_cons_of_neg hn'
        have e3 : List.filter f (a :: rest) = List.filter f rest :=
          List.filter_cons_of_neg hf
        have e4 : List.filter f (a :: List.filter ModelResponsePair.pertGTIsYes rest)
            = List.filter f (List.filter ModelResponsePair.pertGTIsYes rest) :=
          List.filter_cons_of_neg hf
        rw [e1, e2, e3, e4]
        exact ih
    · -- a is in the no class: pertGTIsNo a = true
      have hqn : ModelResponsePair.pertGTIsNo a = true := by
        have e : ModelResponsePair.pertGTIsNo a = !ModelResponsePair.pertGTIsYes a :=
          pertGTIsNo_eq_not a
        rw [e]
        simp [hy]
      by_cases hf : f a = true
      · -- f a = true: a enters all three f-filters
        have e1 : List.filter ModelResponsePair.pertGTIsYes (a :: rest)
            = List.filter ModelResponsePair.pertGTIsYes rest :=
          List.filter_cons_of_neg hy
        have e2 : List.filter ModelResponsePair.pertGTIsNo (a :: rest)
            = a :: List.filter ModelResponsePair.pertGTIsNo rest :=
          List.filter_cons_of_pos hqn
        have e3 : List.filter f (a :: rest) = a :: List.filter f rest :=
          List.filter_cons_of_pos hf
        have e4 : List.filter f (a :: List.filter ModelResponsePair.pertGTIsNo rest)
            = a :: List.filter f (List.filter ModelResponsePair.pertGTIsNo rest) :=
          List.filter_cons_of_pos hf
        rw [e1, e2, e3, e4]
        simp only [List.length_cons] at ih ⊢
        omega
      · -- f a = false: goal is exactly ih
        have e1 : List.filter ModelResponsePair.pertGTIsYes (a :: rest)
            = List.filter ModelResponsePair.pertGTIsYes rest :=
          List.filter_cons_of_neg hy
        have e2 : List.filter ModelResponsePair.pertGTIsNo (a :: rest)
            = a :: List.filter ModelResponsePair.pertGTIsNo rest :=
          List.filter_cons_of_pos hqn
        have e3 : List.filter f (a :: rest) = List.filter f rest :=
          List.filter_cons_of_neg hf
        have e4 : List.filter f (a :: List.filter ModelResponsePair.pertGTIsNo rest)
            = List.filter f (List.filter ModelResponsePair.pertGTIsNo rest) :=
          List.filter_cons_of_neg hf
        rw [e1, e2, e3, e4]
        exact ih

/-- Partition identity for ResponseSet: countPairs over the whole set = sum over
the two perturbed-GT class filters. -/
theorem countPairs_partition (rs : ResponseSet) (f : ModelResponsePair → Bool) :
    countPairs rs f = countPairs (rs.filter ModelResponsePair.pertGTIsYes) f
                     + countPairs (rs.filter ModelResponsePair.pertGTIsNo) f := by
  unfold countPairs
  have h := countPairs_partition_list (rs : List ModelResponsePair) f
  have h1 : ((rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsYes).filter f
      = (rs.filter ModelResponsePair.pertGTIsYes).filter f := rfl
  have h2 : ((rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsNo).filter f
      = (rs.filter ModelResponsePair.pertGTIsNo).filter f := rfl
  rw [h1, h2] at h
  exact h

/-- Helper: filter f l = l when predicate is true for all elements; lengths follow. -/
theorem countPairs_all_true (l : List ModelResponsePair) (f : ModelResponsePair → Bool)
    (h : ∀ r ∈ l, f r = true) : (l.filter f).length = l.length :=
  congrArg List.length (List.filter_eq_self.mpr h)

/-- Helper: filter f l = [] when predicate is false for all elements. -/
theorem countPairs_all_false (l : List ModelResponsePair) (f : ModelResponsePair → Bool)
    (h : ∀ r ∈ l, f r = false) : (l.filter f).length = 0 := by
  have h_nil : l.filter f = [] := by
    induction l with
    | nil => rfl
    | cons r rest ih =>
      have hr : f r = false := h r (List.mem_cons.mpr (Or.inl rfl))
      have hrest : ∀ x ∈ rest, f x = false := fun x hx => h x (List.mem_cons.mpr (Or.inr hx))
      have hneg : ¬f r = true := by rw [hr]; decide
      rw [List.filter_cons_of_neg (p := f) hneg, ih hrest]
  rw [h_nil]
  rfl

/-- Pointwise: constant-yes answer on a yes-GT pair is correct. -/
theorem constCorrect_yes_on_yesClass (r : ModelResponsePair)
    (hgt : r.perturbedGT = Winner.yes) (hans : r.perturbedAnswer = ModelAnswer.yes) :
    r.perturbedCorrect = true := by
  unfold ModelResponsePair.perturbedCorrect
  rw [hgt, hans]

/-- Pointwise: constant-yes answer on a no-GT pair is wrong. -/
theorem constCorrect_yes_on_noClass (r : ModelResponsePair)
    (hgt : r.perturbedGT = Winner.no) (hans : r.perturbedAnswer = ModelAnswer.yes) :
    r.perturbedCorrect = false := by
  unfold ModelResponsePair.perturbedCorrect
  rw [hgt, hans]

/-- The yes-class filter of `balancedPerturbedAccuracy` is `filter pertGTIsYes`. -/
theorem baYesFilter_eq (rs : ResponseSet) :
    (rs : List ModelResponsePair).filter (fun r => match r.perturbedGT with
        | .yes => true | .no => false)
      = (rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsYes := by
  apply List.filter_congr
  intro r _
  show (match r.perturbedGT with | .yes => true | .no => false)
      = match r.perturbedGT with | .yes => true | .no => false
  rfl

/-- The no-class filter of `balancedPerturbedAccuracy` is `filter pertGTIsNo`. -/
theorem baNoFilter_eq (rs : ResponseSet) :
    (rs : List ModelResponsePair).filter (fun r => match r.perturbedGT with
        | .no => true | .yes => false)
      = (rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsNo := by
  apply List.filter_congr
  intro r _
  show (match r.perturbedGT with | .no => true | .yes => false)
      = match r.perturbedGT with | .no => true | .yes => false
  rfl

/-- Class-filter lengths are the class counts. -/
theorem baYesLen (rs : ResponseSet) :
    ((rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsYes).length = rs.pertYesNum := by
  unfold ResponseSet.pertYesNum countPairs
  rfl

theorem baNoLen (rs : ResponseSet) :
    ((rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsNo).length = rs.pertNoNum := by
  unfold ResponseSet.pertNoNum countPairs
  rfl

/-- **Theorem 1 (DEFERRED → resolved)**: a constant-yes predictor on a pool
where both perturbed classes are nonempty has balanced perturbed accuracy
exactly 1/2 — cross-multiplied form `num * 2 = den`. -/
theorem constant_predictor_BA_half (rs : ResponseSet)
    (hY : rs.pertYesNum ≠ 0) (hN : rs.pertNoNum ≠ 0)
    (hans : ∀ r ∈ rs, r.perturbedAnswer = ModelAnswer.yes) :
    ∃ r, rs.balancedPerturbedAccuracy = some r ∧ r.num * 2 = r.den := by
  -- recall on the yes class: every pair correct (answer yes = GT yes)
  have hrecY : (((rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsYes).filter
      (fun r => r.perturbedCorrect)).length
      = ((rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsYes).length := by
    rw [countPairs_all_true]
    intro r hr
    have hm := List.mem_filter.mp hr
    -- hm : r ∈ rs ∧ pertGTIsYes r = true (order: membership first, predicate second)
    have hgt : r.perturbedGT = Winner.yes := by
      cases hg : r.perturbedGT with
      | yes => rfl
      | no =>
        have := hm.2
        simp [ModelResponsePair.pertGTIsYes, hg] at this
    exact constCorrect_yes_on_yesClass r hgt
      (hans r hm.1)
  -- recall on the no class: no pair correct (answer yes ≠ GT no)
  have hrecN : (((rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsNo).filter
      (fun r => r.perturbedCorrect)).length = 0 := by
    rw [countPairs_all_false]
    intro r hr
    have hm := List.mem_filter.mp hr
    -- hm : r ∈ rs ∧ pertGTIsNo r = true
    have hgt : r.perturbedGT = Winner.no := by
      cases hg : r.perturbedGT with
      | yes =>
        have := hm.2
        simp [ModelResponsePair.pertGTIsNo, hg] at this
      | no => rfl
    exact constCorrect_yes_on_noClass r hgt
      (hans r hm.1)
  -- filter agreement + lengths
  have hyes : (rs : List ModelResponsePair).filter (fun r => match r.perturbedGT with
        | .yes => true | .no => false) = (rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsYes :=
    baYesFilter_eq rs
  have hno : (rs : List ModelResponsePair).filter (fun r => match r.perturbedGT with
        | .no => true | .yes => false) = (rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsNo :=
    baNoFilter_eq rs
  have hlenY : ((rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsYes).length = rs.pertYesNum := baYesLen rs
  have hlenN : ((rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsNo).length = rs.pertNoNum := baNoLen rs
  -- Provide the witness and prove the two components
  refine ⟨Rate.mk (rs.pertYesNum * rs.pertNoNum + 0 * rs.pertYesNum) (2 * rs.pertYesNum * rs.pertNoNum), ?_, ?_⟩
  · -- Component 1: rs.balancedPerturbedAccuracy = some (Rate.mk ...)
    -- erw chain (elastic rewrite): the goal after simp is not type-correct at
    -- implicit transparency (countPairs on List-typed filter args), so plain
    -- rw cannot match the if-pattern; erw matches at default transparency.
    simp only [ResponseSet.balancedPerturbedAccuracy]
    have h1 : (rs.filter (fun r => match r.perturbedGT with | .yes => true | .no => false)).length ≠ 0 := by
      intro hcontra
      have : rs.pertYesNum = 0 := by
        rw [← hlenY, ← hyes]
        exact hcontra
      exact hY this
    have h2 : (rs.filter (fun r => match r.perturbedGT with | .no => true | .yes => false)).length ≠ 0 := by
      intro hcontra
      have : rs.pertNoNum = 0 := by
        rw [← hlenN, ← hno]
        exact hcontra
      exact hN this
    erw [ite_eq_right h1]
    erw [ite_eq_right h2]
    erw [hyes, hno]
    unfold countPairs
    erw [hrecY, hrecN, hlenY, hlenN]
  · -- Component 2: (Rate.mk ...).num * 2 = (Rate.mk ...).den
    show (rs.pertYesNum * rs.pertNoNum + 0 * rs.pertYesNum) * 2 = 2 * rs.pertYesNum * rs.pertNoNum
    have h1 : rs.pertYesNum * rs.pertNoNum + 0 * rs.pertYesNum = rs.pertYesNum * rs.pertNoNum := by
      simp
    rw [h1]
    -- Goal: (rs.pertYesNum * rs.pertNoNum) * 2 = 2 * rs.pertYesNum * rs.pertNoNum
    have h2 : (rs.pertYesNum * rs.pertNoNum) * 2 = 2 * (rs.pertYesNum * rs.pertNoNum) :=
      Nat.mul_comm _ _
    have h3 : 2 * (rs.pertYesNum * rs.pertNoNum) = (2 * rs.pertYesNum) * rs.pertNoNum :=
      (Nat.mul_assoc _ _ _).symm
    rw [h2, h3]

/-- Standalone arithmetic: cross-multiplication under balance. -/
theorem cross_mult_balanced (cY cN k : Nat) :
    (cY + cN) * (2 * k * k) = (cY * k + cN * k) * (2 * k) := by
  have e1 : cY * k + cN * k = (cY + cN) * k := (Nat.add_mul cY cN k).symm
  rw [e1]
  -- goal: (cY + cN) * (2 * k * k) = (cY + cN) * k * (2 * k)
  have e2 : (cY + cN) * k * (2 * k) = (cY + cN) * (k * (2 * k)) :=
    Nat.mul_assoc _ _ _
  rw [e2]
  -- goal: (cY + cN) * (2 * k * k) = (cY + cN) * (k * (2 * k))
  have e3 : k * (2 * k) = 2 * k * k := by
    have e4 : k * (2 * k) = k * 2 * k := (Nat.mul_assoc _ _ _).symm
    rw [e4]
    have e5 : k * 2 = 2 * k := Nat.mul_comm _ _
    rw [e5]
  rw [e3]

/-- **Theorem 2 (DEFERRED → resolved)**: under class balance with N ≠ 0,
perturbed accuracy and balanced perturbed accuracy are equal
(cross-multiplied form). -/
theorem acc_eq_BA_under_balance (rs : ResponseSet)
    (hbal : rs.classBalanced) (hN : rs.N ≠ 0) :
    ∃ a b, rs.perturbedAccuracy = some a ∧
      rs.balancedPerturbedAccuracy = some b ∧
      a.num * b.den = b.num * a.den := by
  -- Step 1: N = 2·nY and nY ≠ 0, nN ≠ 0
  have hpart : rs.pertYesNum + rs.pertNoNum = rs.N := pert_partition rs
  have hN2 : rs.N = 2 * rs.pertYesNum := by
    have e : rs.pertYesNum + rs.pertYesNum = rs.N := by
      rw [← hbal] at hpart
      exact hpart
    rw [← e]
    exact (Nat.two_mul _).symm
  have hY0 : rs.pertYesNum ≠ 0 := by
    intro hz
    have : rs.N = 0 := by rw [hN2, hz]
    exact hN this
  have hN0 : rs.pertNoNum ≠ 0 := by
    intro hz
    have : rs.pertYesNum = 0 := by rw [hbal, hz]
    exact hY0 this
  -- Step 2: perturbedAccuracy = some (Rate.mk (countPairs rs pc) N)
  have eacc : rs.perturbedAccuracy =
      some (Rate.mk (countPairs rs ModelResponsePair.perturbedCorrect) rs.N) := by
    rw [ResponseSet.perturbedAccuracy, ite_eq_right hN]
  -- Step 3: BA via erw chain (symbolic — no recall facts needed)
  have hyes : (rs : List ModelResponsePair).filter (fun r => match r.perturbedGT with
        | .yes => true | .no => false) = (rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsYes :=
    baYesFilter_eq rs
  have hno : (rs : List ModelResponsePair).filter (fun r => match r.perturbedGT with
        | .no => true | .yes => false) = (rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsNo :=
    baNoFilter_eq rs
  have hlenY : ((rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsYes).length = rs.pertYesNum := baYesLen rs
  have hlenN : ((rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsNo).length = rs.pertNoNum := baNoLen rs
  have h1 : (rs.filter (fun r => match r.perturbedGT with | .yes => true | .no => false)).length ≠ 0 := by
    intro hcontra
    have : rs.pertYesNum = 0 := by
      rw [← hlenY, ← hyes]
      exact hcontra
    exact hY0 this
  have h2 : (rs.filter (fun r => match r.perturbedGT with | .no => true | .yes => false)).length ≠ 0 := by
    intro hcontra
    have : rs.pertNoNum = 0 := by
      rw [← hlenN, ← hno]
      exact hcontra
    exact hN0 this
  have eBA : rs.balancedPerturbedAccuracy =
      some (Rate.mk
        (countPairs ((rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsYes)
            ModelResponsePair.perturbedCorrect * rs.pertNoNum +
         countPairs ((rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsNo)
            ModelResponsePair.perturbedCorrect * rs.pertYesNum)
        (2 * rs.pertYesNum * rs.pertNoNum)) := by
    simp only [ResponseSet.balancedPerturbedAccuracy]
    erw [ite_eq_right h1]
    erw [ite_eq_right h2]
    erw [hyes, hno]
    unfold countPairs
    erw [hlenY, hlenN]
  -- Step 4: cross-multiplication
  refine ⟨Rate.mk (countPairs rs ModelResponsePair.perturbedCorrect) rs.N,
    Rate.mk
      (countPairs ((rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsYes)
          ModelResponsePair.perturbedCorrect * rs.pertNoNum +
       countPairs ((rs : List ModelResponsePair).filter ModelResponsePair.pertGTIsNo)
          ModelResponsePair.perturbedCorrect * rs.pertYesNum)
      (2 * rs.pertYesNum * rs.pertNoNum),
    eacc, eBA, ?_⟩
  -- Cross-mult goal: a.num * b.den = b.num * a.den
  have hcp : countPairs rs ModelResponsePair.perturbedCorrect =
      countPairs (rs.filter ModelResponsePair.pertGTIsYes) ModelResponsePair.perturbedCorrect
      + countPairs (rs.filter ModelResponsePair.pertGTIsNo) ModelResponsePair.perturbedCorrect :=
    countPairs_partition rs ModelResponsePair.perturbedCorrect
  rw [hcp, hN2, hbal]
  -- Goal after rewrites: (cY + cN) * (2 * nN * nN) = (cY * nN + cN * nN) * (2 * nN)
  exact cross_mult_balanced _ _ _

end Sejmbench
