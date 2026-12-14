import Sejmbench.SeedRule

/-!
# MetricExt — extended metric fields (issue #25, Tier-2 conformance)

Formalizes the extended fields of `seed_rule.py::compute_metric` that Tier 1
did not cover, with `CODEBOOK.md` as the normative source:

* §1 (data model): clubs with fewer than `MIN_TRACK_RECORDS` vote records are
  grouped as `inni`; `margin_all` counts ALL vote records (seed tracks plus
  `inni`), while `margin` counts seed tracks only;
* §2 (metric v0.2): per track with active votes `n = YES + NO + ABSTAIN`,
  `yes_share = YES / n` (abstention counts in the denominator — "an abstention
  is half a dissent, not a hidden yes") and
  `polarization = 1 - |YES - NO| / n` (`0` = unanimous, `1` = exact 50/50
  split); overall polarization uses the same formula over summed track
  tallies, with the implementation convention that `n = 0` reports `0`;
* §4 (invariants): `seed_totals + inni_totals` equals the whole-division
  counts (items 1–3), `n_active + inni active == total active` (item 4), and
  `0 ≤ polarization ≤ 1` (item 5).

Design decisions fixed here:

* Values are exact rational pairs `Frac = (num, den)` of naturals, UNREDUCED.
  The reference implementation reports floats rounded to 4 decimals; rounding
  is a reporting concern (CODEBOOK §2), the pair is the value. The Python
  mirror must compare `num`/`den` directly — `fractions.Fraction` reduces by
  gcd and would not match.
* `polarizationFrac yes no abstain = (n - |YES - NO|) / n` with
  `n = YES + NO + ABSTAIN` is the exact rational value of
  `1 - |YES - NO| / n` (no floor involved: the identity is exact over ℚ).
* The `n = 0` overall convention (`Frac.mk 0 1`, value 0) is a convention,
  not the formula; `overallPolarization_of_pos` states that with at least one
  active vote the definition IS the formula.
* Per-track stats follow `seed_rule.py`: a club appears in `tracks` iff it is
  a track (`MIN_TRACK_RECORDS` records) AND has at least `TRACK_MIN_VOTES`
  active votes — two distinct gates (membership vs reporting).
* Dilution: the Tier-1 integer-core lemma `abs_lt_n_when_abstain` is lifted
  to the full definitions (`natAbs_seed_lt_nActive_of_abstain`): with at
  least one ABSTAIN among the seed tracks the normalized gap
  `|YES - NO| / n_active` sits strictly below 1 — abstention dilutes the
  yes/no disparity and never sharpens it to unanimity; the exact polarization
  pair is correspondingly strictly positive. The upper side ("never inflates")
  is `polarization_num_le_den`. Monotonicity of the gap in the abstain count
  itself is nonlinear and lives in the prose, not in this file (same position
  as the Tier-1 docstring).

Everything proved here is a property of the *specification*. The reference
implementation `seed_rule.py` is validated *independently* by the Tier-2
differential tests (`tests/test_tier2_conformance.py`) against golden vectors
derived from these definitions — never from `seed_rule.py`.

No Mathlib: the extended core is elementary integer arithmetic; the file
builds against bare Lean 4 core so the CI dependency surface stays empty.
-/

namespace Sejmbench

/-! ## Per-club tallies (all five kinds, CODEBOOK §1) -/

/-- Number of YES records of club `c` in the division. -/
def clubYes (d : Division) (c : String) : Nat :=
  (d.filter (fun r => r.club == c && isYesKind r.kind)).length

/-- Number of NO records of club `c`. -/
def clubNo (d : Division) (c : String) : Nat :=
  (d.filter (fun r => r.club == c && isNoKind r.kind)).length

/-- Number of ABSTAIN records of club `c`. -/
def clubAbstain (d : Division) (c : String) : Nat :=
  (d.filter (fun r => r.club == c && isAbstainKind r.kind)).length

/-- Kind predicates for the two non-active kinds (VoteKind has no BEq;
same pattern as the Tier-1 `isYesKind`/`isNoKind`/`isAbstainKind`). -/
def isAbsentKind : VoteKind → Bool
  | .absent => true | _ => false
def isNoVoteKind : VoteKind → Bool
  | .noVote => true | _ => false

/-- Number of ABSENT records of club `c` (non-active; CODEBOOK §1). -/
def clubAbsent (d : Division) (c : String) : Nat :=
  (d.filter (fun r => r.club == c && isAbsentKind r.kind)).length

/-- Number of NO_VOTE records of club `c` (term-3-era non-active; §1). -/
def clubNoVote (d : Division) (c : String) : Nat :=
  (d.filter (fun r => r.club == c && isNoVoteKind r.kind)).length

/-! ## inni aggregation (CODEBOOK §1: clubs below MIN_TRACK_RECORDS) -/

/-- YES records of clubs that are NOT tracks. -/
def inniYes (d : Division) : Nat :=
  (d.filter (fun r => !isTrack d r.club && isYesKind r.kind)).length

/-- NO records of non-track clubs. -/
def inniNo (d : Division) : Nat :=
  (d.filter (fun r => !isTrack d r.club && isNoKind r.kind)).length

/-- ABSTAIN records of non-track clubs. -/
def inniAbstain (d : Division) : Nat :=
  (d.filter (fun r => !isTrack d r.club && isAbstainKind r.kind)).length

/-- ABSENT records of non-track clubs. -/
def inniAbsent (d : Division) : Nat :=
  (d.filter (fun r => !isTrack d r.club && isAbsentKind r.kind)).length

/-- NO_VOTE records of non-track clubs. -/
def inniNoVote (d : Division) : Nat :=
  (d.filter (fun r => !isTrack d r.club && isNoVoteKind r.kind)).length

/-! ## §4 invariants 1–4: the division partitions into tracks and inni -/

/-- Generic length partition: a list splits into the `Q`-selected part and
its complement. -/
theorem filter_length_complement {α : Type} (Q : α → Bool) (l : List α) :
    (l.filter Q).length + (l.filter (fun x => !Q x)).length = l.length := by
  induction l with
  | nil => simp
  | cons a l ih => by_cases h : Q a <;> simp [h] <;> omega

/-- Filter composition commutes (same proof as `Pool.filter_filter_comm`;
restated here under a fresh name so MetricExt stays independent of the Pool
module and both can be imported side by side). -/
theorem filter_filter_swap {α : Type} (P Q : α → Bool) (l : List α) :
    (l.filter Q).filter P = (l.filter P).filter Q := by
  rw [List.filter_filter, List.filter_filter]
  refine List.filter_congr (fun x _ => ?_)
  simp [Bool.and_comm]

/-- Generic count partition under a cut: the `g`-count of the `Q`-part plus
the `g`-count of the complement is the `g`-count of the whole. (List first,
so the element type is inferred from `l` before the predicates.) -/
theorem filter_count_complement {α : Type} (l : List α) (g Q : α → Bool) :
    ((l.filter Q).filter g).length + ((l.filter (fun x => !Q x)).filter g).length
      = (l.filter g).length := by
  rw [filter_filter_swap g Q l, filter_filter_swap g (fun x => !Q x) l]
  exact filter_length_complement Q (l.filter g)

/-- Number of ABSTAIN votes in the whole division (Tier-1 SeedRule defines
`countYes`/`countNo` only; the abstain count completes the §4 partition). -/
def countAbstain (d : Division) : Nat :=
  (d.filter (fun r => isAbstainKind r.kind)).length

/-- CODEBOOK §4 invariant 1: `seed_totals.YES + inni_totals.YES == yes`
(whole-division YES count). -/
theorem countYes_partition (d : Division) : countYes d = seedYes d + inniYes d := by
  unfold countYes seedYes inniYes
  have h := filter_count_complement d (fun r => isYesKind r.kind) (fun r => isTrack d r.club)
  have e1 : (d.filter (fun r => isTrack d r.club && isYesKind r.kind))
      = (d.filter (fun r => isTrack d r.club)).filter (fun r => isYesKind r.kind) := by
    rw [List.filter_filter]
    exact List.filter_congr (fun x _ => by simp [Bool.and_comm])
  have e2 : (d.filter (fun r => !isTrack d r.club && isYesKind r.kind))
      = (d.filter (fun r => !isTrack d r.club)).filter (fun r => isYesKind r.kind) := by
    rw [List.filter_filter]
    exact List.filter_congr (fun x _ => by simp [Bool.and_comm])
  rw [e1, e2]
  omega

/-- CODEBOOK §4 invariant 2: `seed_totals.NO + inni_totals.NO == no`. -/
theorem countNo_partition (d : Division) : countNo d = seedNo d + inniNo d := by
  unfold countNo seedNo inniNo
  have h := filter_count_complement d (fun r => isNoKind r.kind) (fun r => isTrack d r.club)
  have e1 : (d.filter (fun r => isTrack d r.club && isNoKind r.kind))
      = (d.filter (fun r => isTrack d r.club)).filter (fun r => isNoKind r.kind) := by
    rw [List.filter_filter]
    exact List.filter_congr (fun x _ => by simp [Bool.and_comm])
  have e2 : (d.filter (fun r => !isTrack d r.club && isNoKind r.kind))
      = (d.filter (fun r => !isTrack d r.club)).filter (fun r => isNoKind r.kind) := by
    rw [List.filter_filter]
    exact List.filter_congr (fun x _ => by simp [Bool.and_comm])
  rw [e1, e2]
  omega

/-- CODEBOOK §4 invariant 3: `seed_totals.ABSTAIN + inni_totals.ABSTAIN ==
abstain`. -/
theorem countAbstain_partition (d : Division) :
    countAbstain d = seedAbstain d + inniAbstain d := by
  unfold countAbstain seedAbstain inniAbstain
  have h := filter_count_complement d (fun r => isAbstainKind r.kind) (fun r => isTrack d r.club)
  have e1 : (d.filter (fun r => isTrack d r.club && isAbstainKind r.kind))
      = (d.filter (fun r => isTrack d r.club)).filter (fun r => isAbstainKind r.kind) := by
    rw [List.filter_filter]
    exact List.filter_congr (fun x _ => by simp [Bool.and_comm])
  have e2 : (d.filter (fun r => !isTrack d r.club && isAbstainKind r.kind))
      = (d.filter (fun r => !isTrack d r.club)).filter (fun r => isAbstainKind r.kind) := by
    rw [List.filter_filter]
    exact List.filter_congr (fun x _ => by simp [Bool.and_comm])
  rw [e1, e2]
  omega

/-- Active votes of non-track clubs. -/
def inniActive (d : Division) : Nat := inniYes d + inniNo d + inniAbstain d

/-- Active votes of the whole division (all clubs, tracks plus inni). -/
def totalActive (d : Division) : Nat := countYes d + countNo d + countAbstain d

/-- CODEBOOK §4 invariant 4: `n_active + inni active == total active`. -/
theorem nActive_partition (d : Division) : nActive d + inniActive d = totalActive d := by
  unfold nActive inniActive totalActive
  have h1 := countYes_partition d
  have h2 := countNo_partition d
  have h3 := countAbstain_partition d
  omega

/-- Clubs appearing in the division, first-appearance order, deduplicated. -/
def clubList : Division → List String
  | [] => []
  | r :: rs =>
    let rest := clubList rs
    if List.elem r.club rest then rest else r.club :: rest

/-! ## margin_all (CODEBOOK §1: all vote records, seed tracks plus inni) -/

/-- `margin_all`: `(seedYes + inniYes) - (seedNo + inniNo)` over ALL vote
records. Distinct from `margin` (seed tracks only): the two can disagree in
magnitude and even in sign (a small `inni` YES mass can flip the headline
sign against the seed-rule winner — the seed-vs-headline asymmetry the
CODEBOOK documents for term3-s14-v10). -/
def marginAll (d : Division) : Int :=
  ((seedYes d + inniYes d : Nat) : Int) - ((seedNo d + inniNo d : Nat) : Int)

/-- `margin_all` decomposes into the seed margin plus the inni gap. -/
theorem marginAll_eq (d : Division) :
    marginAll d = margin d + ((inniYes d : Int) - (inniNo d : Int)) := by
  unfold marginAll margin
  omega

theorem marginAll_pos_of_gt (d : Division)
    (h : seedYes d + inniYes d > seedNo d + inniNo d) : marginAll d > 0 := by
  unfold marginAll; omega

theorem marginAll_neg_of_lt (d : Division)
    (h : seedYes d + inniYes d < seedNo d + inniNo d) : marginAll d < 0 := by
  unfold marginAll; omega

/-! ## Exact rational values: yes_share and polarization (CODEBOOK §2) -/

/-- Exact rational value as an UNREDUCED numerator/denominator pair of
naturals. The value of the pair is `num / den` over the rationals; the
reference implementation reports `round(value, 4)` — rounding is a reporting
concern, the pair is the value. -/
structure Frac where
  num : Nat
  den : Nat

/-- `yes_share = YES / n` (CODEBOOK §2): abstention counts in the
denominator. -/
def yesShareFrac (yes n : Nat) : Frac := Frac.mk yes n

/-- `polarization = 1 - |YES - NO| / n` (CODEBOOK §2) as the exact pair
`(n - |YES - NO|) / n`, `n = YES + NO + ABSTAIN`. The identity
`1 - |YES-NO|/n = (n - |YES-NO|)/n` is exact over ℚ — no floor involved. -/
def polarizationFrac (yes no abstain : Nat) : Frac :=
  Frac.mk (yes + no + abstain - ((yes : Int) - (no : Int)).natAbs)
    (yes + no + abstain)

/-- CODEBOOK §4 item 5, upper side, for the full definition: the
polarization pair never exceeds 1 (`num ≤ den`). -/
theorem polarization_num_le_den (yes no abstain : Nat) :
    (polarizationFrac yes no abstain).num ≤ (polarizationFrac yes no abstain).den := by
  show yes + no + abstain - ((yes : Int) - (no : Int)).natAbs ≤ yes + no + abstain
  omega

/-- `yes_share` never exceeds 1: `YES ≤ YES + NO + ABSTAIN`. -/
theorem yesShare_num_le (yes no abstain : Nat) :
    (yesShareFrac yes (yes + no + abstain)).num ≤ yes + no + abstain := by
  show yes ≤ yes + no + abstain
  omega

/-- Overall polarization (CODEBOOK §2, "same formula over summed track
tallies"), with the implementation convention that `n = 0` reports `0`
(`Frac.mk 0 1`). The convention is a special case, not the formula —
`overallPolarization_of_pos` states that with at least one active vote the
definition IS the formula. -/
def overallPolarization (d : Division) : Frac :=
  if nActive d = 0 then Frac.mk 0 1
  else polarizationFrac (seedYes d) (seedNo d) (seedAbstain d)

theorem overallPolarization_of_pos (d : Division) (h : 0 < nActive d) :
    overallPolarization d = polarizationFrac (seedYes d) (seedNo d) (seedAbstain d) := by
  unfold overallPolarization
  split
  · omega
  · rfl

theorem overallPolarization_of_zero (d : Division) (h : nActive d = 0) :
    overallPolarization d = Frac.mk 0 1 := by
  unfold overallPolarization
  split
  · rfl
  · omega

/-! ## Abstention dilution, full definition (lifts abs_lt_n_when_abstain) -/

/-- Dilution for the FULL definitions: with at least one ABSTAIN among the
seed tracks, the normalized gap `|YES - NO| / n_active` sits strictly below
1 — abstention dilutes the yes/no disparity and never sharpens it to
unanimity. Direct lift of the Tier-1 integer-core lemma
`abs_lt_n_when_abstain` to `seedYes`/`seedNo`/`seedAbstain`/`nActive`. -/
theorem natAbs_seed_lt_nActive_of_abstain (d : Division) (h : seedAbstain d > 0) :
    ((seedYes d : Int) - (seedNo d : Int)).natAbs < nActive d := by
  have hz := abs_lt_n_when_abstain (seedYes d : Int) (seedNo d : Int) (seedAbstain d : Int)
    (by omega) (by omega) (by omega)
  unfold nActive
  omega

/-- Consequence for the exact pair: with abstentions present the
polarization numerator is at least 1 — the value is strictly positive, never
the unanimous 0. -/
theorem polarization_num_pos_of_abstain (d : Division) (h : seedAbstain d > 0) :
    0 < (polarizationFrac (seedYes d) (seedNo d) (seedAbstain d)).num := by
  have hlt := natAbs_seed_lt_nActive_of_abstain d h
  unfold nActive at hlt
  show 0 < seedYes d + seedNo d + seedAbstain d - ((seedYes d : Int) - (seedNo d : Int)).natAbs
  omega

/-- Overall consequence (CODEBOOK §4 item 5, strict side): a division with
at least one seed-track abstention has strictly positive overall
polarization. -/
theorem overall_polarization_pos_of_abstain (d : Division) (h : seedAbstain d > 0) :
    0 < (overallPolarization d).num := by
  have hpos : 0 < nActive d := by unfold nActive; omega
  rw [overallPolarization_of_pos d hpos]
  exact polarization_num_pos_of_abstain d h

/-! ## Per-track statistics (CODEBOOK §2; seed_rule.py `tracks` block) -/

/-- `TRACK_MIN_VOTES` (seed_rule.py): a track with fewer than 5 ACTIVE votes
is not scored in `tracks`. Distinct gate from `MIN_TRACK_RECORDS`
(membership): a club can be a track and still be absent from `tracks`. -/
def TRACK_MIN_VOTES : Nat := 5

/-- Active votes of club `c` (`n = YES + NO + ABSTAIN`, CODEBOOK §2). -/
def trackActive (d : Division) (c : String) : Nat :=
  clubYes d c + clubNo d c + clubAbstain d c

/-- A club appears in `tracks` stats iff it is a track AND has at least
`TRACK_MIN_VOTES` active votes (seed_rule.py: `if n < TRACK_MIN_VOTES:
continue`). -/
def trackScored (d : Division) (c : String) : Bool :=
  isTrack d c && decide (trackActive d c ≥ TRACK_MIN_VOTES)

/-- Propositional view of `trackScored`. -/
theorem trackScored_iff (d : Division) (c : String) :
    trackScored d c = true ↔ IsTrack d c ∧ trackActive d c ≥ TRACK_MIN_VOTES := by
  simp only [trackScored, Bool.and_eq_true, isTrack_iff, decide_eq_true_iff]

/-- Clubs that appear in `tracks` stats, first-appearance order. -/
def scoredTracks (d : Division) : List String :=
  (clubList d).filter (fun c => trackScored d c)

/-- Clubs that are NOT tracks (the `inni` group), first-appearance order. -/
def inniClubs (d : Division) : List String :=
  (clubList d).filter (fun c => !isTrack d c)

/-- `yes_share` of a club's track stats row. -/
def trackYesShare (d : Division) (c : String) : Frac :=
  yesShareFrac (clubYes d c) (trackActive d c)

/-- `polarization` of a club's track stats row. -/
def trackPolarization (d : Division) (c : String) : Frac :=
  polarizationFrac (clubYes d c) (clubNo d c) (clubAbstain d c)

theorem trackActive_pos_of_scored (d : Division) (c : String)
    (h : trackScored d c = true) : 0 < trackActive d c := by
  have h2 := (trackScored_iff d c).mp h
  unfold TRACK_MIN_VOTES at h2
  omega

/-- CODEBOOK §4 item 5 for per-track polarization: the pair never exceeds 1
(holds for every club; in particular for every scored track). -/
theorem track_polarization_le_one (d : Division) (c : String) :
    (trackPolarization d c).num ≤ (trackPolarization d c).den :=
  polarization_num_le_den (clubYes d c) (clubNo d c) (clubAbstain d c)

/-- Per-track `yes_share` never exceeds 1. -/
theorem track_yesShare_le (d : Division) (c : String) :
    (trackYesShare d c).num ≤ trackActive d c := by
  show clubYes d c ≤ clubYes d c + clubNo d c + clubAbstain d c
  omega

end Sejmbench
