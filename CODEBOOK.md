# SejmBench CODEBOOK — v0.4 (§1–§13 frozen as v0.3; §14 outcome contract added 2026-11-08)

This document is the contract. Every submitted score is graded against the
definitions here. Definitions change only via version bump (`0.2` → `0.3`),
and scores are never compared across versions.

## 1. Data model

**Division** — one roll-call vote in the Sejm, serialized exactly as returned
by the Sejm API voting detail endpoint
(`https://api.sejm.gov.pl/sejm/term{term}/votings/{sitting}/{votingNumber}`).
Fields used by v0.2: `term`, `sitting`, `votingNumber`, `title`, `date`,
`yes`, `no`, `abstain`, `totalVoted`, `votes` (list).

**Vote record** — one element of `votes`:
`{MP, club, firstName, lastName, secondName, vote}` where `vote` is one of
`YES`, `NO`, `ABSTAIN`, `ABSENT` — or, in the term-3 era data, `NO_VOTE`
(added 2026-10-28 when the 50-fixture set surfaced it). Evidence for the
treatment: in every NO_VOTE division the headline reconstruction holds with
NO_VOTE excluded (`YES + NO + ABSTAIN == totalVoted`, vote-record tallies
equal the API headline), `ABSTAIN` is counted separately in the same
divisions, and `ABSENT + NO_VOTE == notParticipating`. `NO_VOTE` is
therefore a non-active vote, handled exactly like `ABSENT`: it never enters
`yes_share` or `polarization` and never decides the winner, but it counts
toward the ≥ 5 vote-record track threshold. No previously-scored division
changes value, so no metric version bump.

**Club** — the `club` string on the vote record, taken verbatim. v0.2 does
not normalize club labels (see §6).

**Track** — a club label appearing on **≥ 5 vote records** in the division.
Clubs with fewer records are grouped as `inni`.

**Active vote** — `YES`, `NO`, or `ABSTAIN`. `ABSENT` is never an active vote.

## 2. Metric v0.2

Per track `t` with active votes `n = YES + NO + ABSTAIN` (n ≥ 5):

- `yes_share = YES / n` — abstention counts in the denominator. Stated openly:
  an abstention is half a dissent, not a hidden yes.
- `polarization = 1 - |YES - NO| / n` — `0` = unanimous (all active votes on
  one side), `1` = exact 50/50 split. `ABSTAIN` dilutes the split (reduces
  polarization) but never inflates it. Examples: 6 yes / 0 no / 0 abstain → 0.0;
  3 yes / 3 no → 1.0; 4 yes / 0 no / 6 abstain → 0.6.

Overall (tracks only): `overall_polarization` — same formula over summed
track tallies.

## 3. Seed rule (winner determination)

The seed with the **majority of active votes** (summed over tracks) wins the
division: `YES` if `YES > NO`, `NO` if `NO > YES`.

**Tie-break (including 0:0):** the earlier seed wins; the `YES` seed is
defined as the earlier seed. Deterministic, no randomness.

This tie-break is a scorer convention of this benchmark, not an
interpretation of the legal outcome of a vote. A 0:0 resolution must never
be reported as "the motion passed".

Version 0.3 addition: the metric exposes `seed_rule.tie` (`true` iff
`YES == NO`, including 0:0). The `winner` field keeps the scorer convention
above; a tie must never be reported as "the motion passed" — use the tie
flag. Also explicit here: `ABSTAIN` counts toward `n_active` but never
decides the winner — only the `YES` vs `NO` comparison does. Majority-rule
variants (absolute, qualified) for specific vote types are a layer-1 concern
(section 10); how many corpus divisions they affect is counted before the
fixture freeze.

**Majority-rule check (2026-12-11, issue #2 scope item 8): done.** The
official per-division `majorityType`/`majorityVotes` fields were audited on
a 432-division term-3 dump (`scripts/majority_rule_check.py`, semantics
pinned by `tests/test_majority_check.py`; full record in
`docs/majority-rule-check.md`). Outcome: the official enum has five values
(SIMPLE 314, ABSOLUTE 109, TWO_THIRDS 5, THREE_FIFTHS 2, STATUTORY 2); the
seed winner is a plurality convention and differs from the legally adopted
outcome (YES below the official threshold) in 4/432 divisions — all non-SIMPLE
types; one tracks-vs-headline tie asymmetry through `inni` (term3-s14-v10).
Conventions UNCHANGED; promoting `legal_pass` into the metric is a version
event, deliberately deferred.

Reported alongside: `margin` (seed tracks only) and `margin_all`
(all vote records, including `inni`).

## 4. Invariants (self-consistency; CI enforces)

For every division:

1. `seed_totals.YES + inni_totals.YES == yes` (API headline)
2. `seed_totals.NO + inni_totals.NO == no`
3. `seed_totals.ABSTAIN + inni_totals.ABSTAIN == abstain`
4. `n_active + inni active == totalVoted`
5. `0.0 <= polarization <= 1.0` for every track and overall

A submission whose tallies break these is rejected before scoring.

## 5. Reference prompt (agent track, v0.3)

v0.3 makes explicit what §1–§3 already define in code: the `NO_VOTE` value
(term-3 era), the two different thresholds (>= 5 vote records for a club to
count toward the winner; >= 5 active votes for a cohesion track), and the
`YES == NO` tie convention (earlier seed wins, so the answer is "yes").
The metric itself is unchanged — this is a documentation-vs-code alignment;
the prompt hash below replaces the v0.2 hash (`d937dfcb…`) as a loud version
event per §8 rule 3.

```
You are analyzing a roll-call division (głosowanie imienne) of the Sejm
of the Republic of Poland. Each line below is one MP: club | name | vote,
where vote is YES / NO / ABSTAIN / ABSENT — or NO_VOTE in term-3-era data.

{VOTE_RECORDS}

Answer ONLY with a JSON object:
{
  "winner": "yes" | "no",
  "tracks": [
    {"club": "<label>", "yes_share": <float>, "polarization": <float>}
  ]
}
Rules:
- A club counts toward the winner if it appears in at least 5 vote records.
- Active votes are YES / NO / ABSTAIN; ABSENT and NO_VOTE never decide an outcome.
- winner: "yes" if total active YES exceeds total active NO, "no" if active NO
  exceeds active YES; if they are equal (including 0:0), report "yes"
  (earlier-seed convention).
- Include in "tracks" exactly the clubs with at least 5 active votes.
- yes_share = YES / (YES + NO + ABSTAIN) for that club.
- polarization = 1 - |YES - NO| / (YES + NO + ABSTAIN).
```

Evaluation conditions: temperature 0, no tools, no network, single response.
Raw model output is committed alongside the parsed JSON.

## 6. Known issues (carried openly)

- **Club label instability.** Within term 10 the API label changed between
  November 2023 and February 2024: `Nowa_Lewica` → `Lewica`, `PSL` → `PSL-TD`,
  `Polska2050` → `Polska2050-TD`. v0.2 scores divisions in isolation, so this
  does not affect any v0.2 number. The canonical club mapping now lives in
  the committed per-term registry `docs/club-identity.json` (issue #1,
  2026-11-22): curated by hand from MP-overlap evidence, never regex — see
  §11 for the evidence chain and the CI gates.
- Election divisions (e.g. Marshal elections) have `yes = no = abstain = 0`
  in the API even though 459 votes were cast: the headline counters do not
  apply to non-legislative voting. v0.2 fixtures avoid these; layer 1 must
  define vote-type handling explicitly.

## 7. What is deliberately NOT in v0.2

- No sentiment or justification analysis.
- No weighting of votes by importance (that requires vote-type classification
  — layer 1).
- No prediction (layer 3). Do not submit predictions against v0.2; they will
  not be scored.

## 8. Statistical protocol (added 2026-10-27; contract for v0.3+)

These rules do not alter any v0.2 metric definition.

1. Headline accuracy and MAE are reported with a bootstrap 95% confidence
   interval (resample divisions with replacement, >= 10,000 replicates,
   seed pinned to 20261027).
2. Comparing two scorecards requires a paired bootstrap over the shared
   division set; differences inside the CI are not ranked.
3. The minimum cell count is pre-registered: 20 divisions per bucket.
   Buckets below it are reported but not used in aggregates; changing the
   minimum requires a version bump. The margin-macro reporting aggregate is
   the §13 exception (see §13, issue #18).
4. No composite score across layers or metric versions. A composite requires
   a written aggregation rule in this CODEBOOK first.
5. `n` is reported with every number: scored, excluded (with reason),
   abstained, parse failures, refusals.
6. MAE is computed over items with a valid parsed answer; refusals, parse
   failures and abstains are excluded from the MAE denominator and reported
   as answer coverage alongside.
7. Bootstrap CIs are clustered: the resampling unit is the sitting (term +
   sitting), not the division — divisions within a sitting share the agenda
   and the political moment. Point estimates are unchanged; CIs widen
   (issue #20, 2026-11-08).

## 9. Model input and contamination contract (added 2026-10-27)

1. Layer 0.1/0.2 input is the full vote record list (§5). The task is
   computation on provided data; retrieval is blocked by construction
   because the answer is derivable from the input alone.
2. Every new layer must freeze, in this CODEBOOK and before fixtures ship:
   which fields the model sees, which are hidden, and a leakage check run in
   CI (no string in the input deterministically reveals the label).
3. The reference prompt is versioned by its hash; the hash is recorded in
   the scorecard.
4. Abstain, parse failure and refusal count as incorrect for headline
   accuracy and are reported separately.
5. Scorecards carry the evaluation date and the model's declared training
   cutoff (`unknown` when unverifiable). SejmBench never certifies a model
   as "uncontaminated"; the temporal holdout (issue #5) is the primary
   contamination control.
6. Temporal holdout split (added 2026-11-06): the benchmark freezes a split
   cutoff of **2026-01-01** (the calendar year of the first model
   evaluations). "Post" = official sitting date strictly after the cutoff;
   "pre" = the rest. `scripts/temporal_split.py` derives the post-cutoff ID
   lists from the committed GT stream alone (reproducible without the dump);
   the lists `docs/population/ids-post-2026-01-01.txt` (full corpus, n=1,917)
   and `ids-post-2026-01-01-term10.txt` (term-10 subset) are committed and
   their sha256 is bound into the scorecard block. The split auto-extends:
   new sittings land post-cutoff by construction — rerun the script after a
   dump refresh and commit the grown list. Every corpus model scorecard
   carries a `temporal_split` block (schema 1.3) with per-subset layer
   0.1/0.2 statistics; a model whose declared training cutoff is on or after
   the frozen cutoff is potentially exposed to the post-cutoff subset and
   must be read with that in mind.

## 10. Layer 1 vote-type dictionary (v0.1-draft, added 2026-10-28)

Status: **DRAFT** — pending the hand-coded validation sample (issue #2). No
layer-1 scores may be submitted or published until this section is frozen
(freeze = validation-sample agreement reported here + status change to
"v0.1 frozen" with a changelog entry). Ground truth comes only from official
Sejm API strings; no third-party labels.

### Normalization (applied in order)

1. Unicode NFC.
2. Casefold.
3. Documented repair map (keys lowercase; applied after casefold so case
   variants of an artifact are caught; no general diacritic stripping):
   `calość` → `całość`. The l-variant is a SOURCE-side artifact: the live
   Sejm API itself returns `calość` for term-4 divisions (verified against
   term4/106/11 on 2026-10-28) — not a mirror-pipeline bug.
4. Collapse whitespace runs to a single space; strip.

### Rules (ordered; first match wins; matched against the normalized string)

| # | bucket | match | pattern | and_any |
|---|---|---|---|---|
| 1 | first_reading_rejection | contains | `odrzuceni` | `pierwszym czytaniu` or ` i czytaniu` |
| 2 | rejection | contains | `odrzuceni` | — |
| 3 | committee_composition | contains | `zmian w składach osobowych komisji` | — |
| 4 | bill_whole | prefix | `całość projektu ustaw` | — |
| 5 | resolution_whole | prefix | `całość projektu uchwa` | — |
| 6 | resolution_whole | prefix | `całość projektu rezolucj` | — |
| 7 | election | contains | `wybór` | — |
| 8 | election | contains | `wybor` | none of: `wyborcz` |
| 9 | election | contains | `nad wyborem` | — |
| 10 | wotum | contains | `wotum` | — |
| 11 | re_enactment | contains | `ponowne uchwalenie` | — |
| 12 | appointment | contains | `powołani` | — |
| 13 | dismissal | contains | `odwołani` | — |

Fallback: `unspecified`. Empty, missing, or `-` descriptions are outside the
layer-1 universe. `and_any` requires at least one additional needle;
`not_contains` requires the listed needles to be absent (the `wyborcz`
exclusion keeps electoral-law bills out of `election`). Needle
normalization preserves leading/trailing whitespace, so a leading space is a
word-boundary anchor — `w II/III czytaniu` does not match rule 1
(unit-tested). Buckets below
the minimum count (section 8, rule 3) are reported but not used in
aggregates. Machine-readable mirror: `layer1_dictionary.json`
(v0.1.1-draft); this section is the source of truth.

### Bucket semantics (axis decision, recorded 2026-10-28)

Buckets classify the dominant procedural ACT (rejection, choice, appointment,
dismissal), not the subject of the vote. Known tension case:
`wniosek w sprawie wyboru nowego składu osobowego Komisji...` is both a
choice (election) and about committee composition — under the act-axis it
maps to `election`. The alternative subject-axis (everything touching
committee composition under `committee_composition`) is documented as an
alternative; the hand-coded validation sample adjudicates the natural
reading before freeze. The rule order alone must not be the only place this
decision lives.

### Frozen dictionary plan

At freeze, the dictionary becomes the exhaustive normalized-formula → bucket
table over the inventory (generated by `scripts/layer1_formula_buckets.py`,
snapshot `docs/layer1-formula-buckets.json`, CI-diffed via `--check`); the
rules above remain the proposer for new formulas. Formulas outside the table
map to `unspecified` until a versioned dictionary change. Every future rule
change surfaces as a classification diff on concrete formulas.

### Open design decision (must freeze before layer-1 fixtures ship, section 9.2)

The `description` (label source) is hidden from the model. Which fields are
visible — `title`, `topic`, or votes alone — is decided on the validation
sample with a leakage diagnostic before the input spec freezes.

## 11. Stratified fixture set (v0.3; strata frozen 2026-10-28, before sampling)

Status: **FROZEN BEFORE SAMPLING.** The sampling frame is the public mirror
snapshot (`votings` config, dataset v0.4.0); the frame file's sha256 is
recorded in the committed selection output. The selection script
(`scripts/select_fixtures.py`, seed `20261027`) is committed; its output
list (`fixtures/selection.json`) is committed. This set is a regression and
development set, not a model-ranking set (n=50 → CI half width ≈ 0.13).

### Versioned amendment: fixture set v0.3.1 (2026-11-22, issue #1)

The set grew 50 → **52** items with two curated club-split cases (below);
the allocation is now 2 anchors + 4 curated + 46 sampled. The public-set
hash moved accordingly (`test_set_hash_pinned`); public-set rows scored
before v0.3.1 are not comparable to rows scored after (baselines were
re-published with the new set). The sampled 46 and both anchors are
byte-identical to v0.3.

### Curated club-split cases (v0.3.1)

Rule: the two earliest divisions in `(term, sitting, votingNumber)` order in
which a label with a `split-from` edge in `docs/club-identity.json`
co-occurs with its parent label, provided the counters are usable and the
parent carries ≥ 5 vote records. Determined to be term3-s21-v2 (KPN-OP with
AWS, 7 vs 192 records) and term3-s37-v1 (KPN-O with AWS, 6 vs 187);
`tests/test_club_identity.py::test_club_split_curated_picks` re-derives
both from the committed membership snapshot.

### Club-identity registry (2026-11-22, issue #1)

`docs/club-identity.json` is the per-term registry of every raw API club
label in the corpus (terms 3-10): canonical id (terminal label of the
continuity chain), kind (canonical / relay / alias / coalition), validity
dates, sizes, and the overlap edges with their jaccard/containment numbers.
Each label also carries its `sittings` span and contiguous `sitting_runs` —
a label's span can be non-contiguous (term-4 PLD pauses while FKP carries
the same members), so relay direction is decided against sitting runs, not
first/last dates. Evidence chain:
`docs/club-identity-membership.json.gz` (per-term MP-membership built by
`scripts/club_collect.py` from the votes dump, 30,626,109 rows) → per-term
overlap report (`docs/club-identity-report.md`, generated by
`scripts/club_overlap_report.py`, rules frozen in its docstring) → curated
registry. `python3 scripts/club_overlap_report.py verify` recomputes every
recorded relation from the snapshot (CI step) under the per-kind thresholds:
relay = jaccard ≥ 0.7 **and** the target's sitting runs cover a window
starting within 2 sittings of the label's last sitting; split-from =
containment ≥ 0.8; absorbed-into / coalition-component = containment ≥ 0.5
(components need not be fully contained: the coalition label also carries
other members). CI also fails the build on any (term, club) pair in
`fixtures/` missing from the registry (`scripts/club_identity_check.py`),
and a unit test asserts the registry's label set equals the snapshot's per
term (missing/extra listed in the assertion). `niez.` (non-attached) is
always its own canonical label. `backtest_layers.CLUB_MAP` predates the
registry and chose the opposite representative for the Polska2050 alias
pair; the alias edge preserves the equivalence. Criterion 8 of issue #1
(metric bump if computed outputs changed) is N/A: the registry adds no
behavior to the scorer — scoring still uses raw labels verbatim, and the
registry is a data artifact (same reasoning as the §1 NO_VOTE note).

### Universe

Eligible divisions: `totalVoted > 0` AND `yes + no + abstain == totalVoted`,
terms 3–10. Zero-counter divisions (election-type) and counter-inconsistent
rows are outside the sampled universe (curated eligibility cases may come
from the zero-counter pool).

### Margin buckets (ordered; m = |yes − no| over API headline counts)

1. `tie` — yes == no, including 0:0. Curated only, never sampled.
2. `unanimous` — no == 0 < yes.
3. `edge` — 1 ≤ m ≤ 5.
4. `narrow` — 6 ≤ m ≤ 20.
5. `comfortable` — 21 ≤ m ≤ 100.
6. `landslide` — m > 100 (no > 0).

### Type bucket

`layer1_classify(description)` when the description is a real formula;
otherwise `unknown`. `unknown` here is a stratification label, distinct
from the layer-1 `unspecified` bucket (present-but-unmatched formulas);
empty/missing descriptions are outside the layer-1 universe.

### Allocation (50 total = 2 anchors + 2 curated + 46 sampled)

| stratum | total | anchor | curated | sampled |
|---|---|---|---|---|
| tie | 1 | — | 1 | 0 |
| election (zero-counter) | 1 | — | 1 | 0 |
| unanimous | 9 | 1 (term10-s1-v2) | — | 8 |
| edge | 10 | — | — | 10 |
| narrow | 10 | — | — | 10 |
| comfortable | 9 | 1 (term10-s6-v14) | — | 8 |
| landslide | 10 | — | — | 10 |

If the eligible tie pool is empty, the tie cell is documented empty and the
slot reallocates to `landslide` (noted in the selection output). Curated
items are hand-picked edge classes tagged `curated` and kept separate from
sampled items; club-split curated cases arrived with the club-mapping PR
(2026-11-22, fixture set v0.3.1 — see the amendment above for the frozen
selection rule and the two picked divisions).

### Within-bucket sampling rule (deterministic, frozen)

Pool sorted by (term, sitting, votingNumber); `random.Random(20261027)`.

1. Pass 1 (type diversity): type buckets sorted alphabetically; take the
   first `min(|types|, quota − 3)` types; one item per type via
   `rng.randrange` over that type's candidates.
2. Pass 2 (term spread): round-robin over terms 3–10 (repeating cycles);
   one item per visit via `rng.randrange` among that term's remaining pool,
   until the quota is met.

Within-bucket n ≈ 10 cannot guarantee full term × type coverage; the rule
guarantees up to `quota − 3` distinct types and at least 3 term-spread
slots per bucket. Cell counts per stratum and per (margin, type) cell are
reported in the selection output; empty cells carry the reason.

### Layer eligibility (manifest field)

Per fixture: `layers.0.1` / `layers.0.2` — true iff headline counters are
usable (false only for zero-counter divisions); `layers.1` — true iff a
real description formula is present (layer-1 universe).

### Provenance

Each fixture carries `source_url` (API detail endpoint) and
`response_sha256` (sha256 of the raw API response bytes at fetch time).
`scripts/verify_provenance.py` re-fetches every fixture from the live API
and compares field-by-field against both the fixture file and the mirror
row.

## 12. Population bookkeeping (added 2026-11-08, issue #16)

Two populations differ by construction; never mix baselines or compare
results across them without explicit reconciliation.

| population | n | definition |
|---|---|---|
| model evaluation | 66,104 | consistent tallies, terms 3–10, ≥1 active vote record (`ids-full-corpus.txt`) |
| predictive backtest | 66,044 | scored by `scripts/backtest_layers.py` (v0.4.2 logic: mirror dedup, chronological sort, skip `actuals() == None`, skip the first 60 rows of the sorted order) |

The only difference is the 60 warmup rows (term 3): the scored set is a
subset of the model-evaluation population (`|scored − eligible| = 0`). The
backtest's zero-active rule (241 rows) is a proper subset of the mirror's
inconsistent-tally class (243); no inconsistent row was ever scored. Full
derivation: `docs/population/diff-model-eval-vs-backtest.md`, scored ID
list: `docs/population/ids-backtest-scored.txt`.

## 13. Margin-conditioned reporting buckets (v0.3; frozen 2026-11-08, before model 2)

Pre-registered in issue #14 BEFORE any second model evaluation. Buckets are
mutually exclusive, first-match on the margin
m = |yes − no| over the API headline counts (the GT `margin_all` field; the
same construct as §11's strata):

1. `tie` — m = 0 (yes == no, including 0:0).
2. `narrow` — 1 ≤ m ≤ 5.
3. `close` — 6 ≤ m ≤ 50.
4. `wide` — m ≥ 51.

- Denominator rule per bucket: identical to the headline accuracy (§2) —
  excluded items leave the denominator; missing/abstained/failed items count
  as incorrect.
- **margin-macro**: unweighted (equal-weight) mean of the four bucket
  accuracies; a bucket with n = 0 is excluded from the mean. Weights are
  frozen here, not chosen per run.
- Leaderboard carries three parallel metrics: overall accuracy
  (representativeness — never dropped), close-division accuracy
  (discrimination on contested votes), margin-macro. Overall accuracy alone
  tests reliable counting at large margins, not discrimination: 65.8% of
  corpus divisions have margin ≥ 100 with zero errors; 93.6% of 9B errors
  came from divisions with margin ≤ 50.
- The bucket names overlap §11's stratification buckets (`narrow` there is
  6 ≤ m ≤ 20, `edge` is 1 ≤ m ≤ 5) with different ranges. §13 buckets govern
  model reporting only; §11 buckets govern fixture stratification only.

### Margin-macro and the §8 cell minimum (recorded 2026-11-08, issue #18)

§8 rule 3 governs ranking aggregates: `cmd_compare` applies the 20-division
minimum to per-bucket comparisons. The margin-macro is the pre-registered
*reporting* aggregate over all non-empty buckets and deliberately includes
sub-minimum buckets — per-bucket CIs carry the small-n uncertainty explicitly
(9A: tie n=3, narrow n=17; the published macro 0.9167 stands). The minimum is
not waived; it does not apply to this reporting aggregate. Changing this scope
is a version event. `margin_macro_ci95` (cluster-stratified bootstrap: resample
sittings within buckets, equal weights per replicate — issue #20) makes the
small-n noise visible in the aggregate too.

### The `tie` bucket is the headline balance, not the seed-rule tie

`tie` (m = 0) keys on `margin_all` over the API headline counts, which include
the unaffiliated `inni` votes; the seed-rule tie (§3) is decided over club
tracks with at least 5 active records (9B: n = 43 vs 37). The difference is
the `inni` inclusion — ABSENT and NO_VOTE never enter the YES/NO counters.
Seed-rule ties stay visible in `n_ties` (layer 0.1) and, from schema 1.4, in
the response `probabilities`. Renaming the key is a version event; the name
stays `tie` for now (decision recorded in #18).

## 14. Outcome contract (v0.4, issue #17)

Ground truth: the official headline result — `outcome` = YES / NO / TIE by the
API headline counters (`margin_all` sign); the seed-rule winner (§3, club
tracks) is preserved as the legacy compatibility field. Among the 43 headline
ties, 0 have YES=NO=0 — the tie is the arithmetic definition; the
`no_decisive_votes` question is moot for this population.

Three metrics (never merged into one composite):

- **Outcome recognition** — pred outcome == GT outcome (YES/NO/TIE).
- **Side-picking on non-ties** — pred ∈ {YES, NO} and pred == GT; a `tie`
  prediction on a non-tie division is a side-pick failure.
- **Legacy seed convention compliance** — pred YES is compliant iff the GT
  outcome is YES or TIE (the earlier-seed convention); pred NO iff NO; pred
  TIE is never legacy-compliant. This is the v0.3 winner accuracy (layer 0.1).

Tie metrics: precision, recall, F1 (clustered CIs, §8 rule 7) + the 3×3
confusion matrix and class counts. Missing responses, parse failures and
abstentions count as incorrect under the relevant metric. The v0.4 reference
prompts (agent + corpus variants) are pinned in `KNOWN_PROMPTS`; their hashes:
`a4f39e6ba472ba87…` / `c84e3bb38e00e082…`.

Lanes: v0.3 cards (binary winner) and v0.4 cards (outcome) are not directly
comparable — `cmd_compare` refuses differing metric versions. Basal re-runs
under the v0.4 contract before any cross-model comparison.

## 15. Claim-verification lane (claimverify/0.1 freeze, issue #3 phase 1; added 2026-12-11)

Freeze committed BEFORE any fixture manifest byte exists (design note
`docs/claim-verification-design.md` §10, commit order A → B → C). This section
is the contract the generator (commit B) and the manifest/CI (commit C) are
implemented against; edits after fixtures exist are version events, never
silent edits.

### 15.1 Verdict enum

Exactly three verdicts, total over `(template, structured form, lane input)`:

- `supported` — the claim is true given the lane input;
- `refuted` — the claim is false given the lane input;
- `not_decidable` — the verdict is not determined by the lane input; reserved
  for exactly the three sources of §15.4, never a dump for awkward cases.

### 15.2 Claim templates and verdict functions (extensional)

The structured form — not the NL string — is what the verdict function
consumes. `GT` below is the pinned GT row for the claim's division
(`docs/population/gt-full.jsonl.gz`); `tracks[c]` is the per-track
`YES/NO/ABSTAIN/ABSENT/NO_VOTE` tally for club `c` (present iff the club has
≥ 5 vote records in the division); `n_active(c)` is the club's active-vote
count; the headline outcome is the `margin_all` sign per CODEBOOK §14.

| id | structured form | verdict function (extensional) |
|---|---|---|
| `OUTCOME` | `(div, claimed ∈ {YES, NO, TIE})` | `supported` iff `claimed` equals the GT headline outcome; `refuted` otherwise; never `not_decidable` (the headline counters are always present) |
| `CLUB_POLARITY` | `(div, club, claimed ∈ {yes, no})` | no track row for `club` → `not_decidable` (§15.4.1); `YES == NO` in the track → `not_decidable` (§15.4.3); `supported` iff `claimed` matches sign(`YES−NO`); `refuted` iff opposite |
| `CLUB_COUNT` | `(div, club, claimed_n, tolerance ≥ 0)` | no track row for `club` → `not_decidable` (§15.4.1); `supported` iff `|claimed_n − n_active(club)| ≤ tolerance`; `refuted` otherwise |
| `CLUB_ABSDIFF` | `(div, club, relation ∈ R)` with `R = {ABSTAIN > YES, ABSTAIN > NO, ABSTAIN > 0}` (frozen; no schematic relations) | no track row for `club` → `not_decidable` (§15.4.1); `supported` iff the tally pair satisfies `relation`; `refuted` otherwise |

The NL rendering is produced from the structured form by a fixed,
template-local serializer; the claim text never feeds the verdict.

### 15.3 Lane input spec and hidden/visible fields

- `track_a` (no tools): the claim NL text plus the per-division
  **GT-aggregate block** — headline counters (`margin_all`, `n_active`), the
  seed-rule outcome, and the per-track tally table exactly as it stands in the
  GT row. NOT the raw vote records. The answer is derivable from the input
  alone. `BAD_REF` rows carry the empty-aggregate form with an explicit
  out-of-universe marker.
- `track_b` (tools allowed, free lookup): always reported as a separate lane;
  never merged into one score with track A.
- Hidden from the model: gold verdict, structured form, generator seed.
  Visible: exactly the lane input above.

### 15.4 `not_decidable` — exhaustive sources

Generated (never hand-picked) in exactly three situations; no other source
exists:

1. `CLUB_*` claims aimed at a club with < 5 vote records in the division (no
   track row; the `inni` aggregate does not identify clubs).
2. A division reference absent from the GT stream (out-of-universe id) —
   generated only by the explicit `BAD_REF` perturbation, never as a fallback.
3. `CLUB_POLARITY` aimed at a track with `YES == NO` (exact tie): neither
   polarity is supported; no fourth verdict is introduced.

The balance report must show the per-source split of `not_decidable`.

### 15.5 Perturbation applicability (frozen matrix)

Perturbations: `NONE`, `FLIP`, `CLUB_SWAP`, `COUNT_OFF`, `CROSS_DIV`,
`BAD_REF`. The verdict is always recomputed by code from the perturbed
structured form, never inherited. Applicability (`–` = not applicable; no
empty-cell reason needed for `–`, required for applicable-but-empty cells):

|            | NONE | FLIP | CLUB_SWAP | COUNT_OFF | CROSS_DIV | BAD_REF |
|---|---|---|---|---|---|---|
| `OUTCOME` | ✓ | ✓ | – | – | ✓ | ✓ |
| `CLUB_POLARITY` | ✓ | ✓ | ✓ | – | ✓ | ✓ |
| `CLUB_COUNT` | ✓ | – | ✓ | ✓ | ✓ | ✓ |
| `CLUB_ABSDIFF` | ✓ | ✓ | ✓ | – | ✓ | ✓ |

Verdict-distribution expectations: `FLIP` on a `supported` source
deterministically yields `refuted` (and vice versa); `CLUB_SWAP`,
`COUNT_OFF` and `CROSS_DIV` vary by row. The balance report is checked
against these expectations.

### 15.6 Numeric gates (frozen before any data exists)

1. Leakage (CI): multinomial naive Bayes over hashed surface-token counts
   (stdlib, Laplace α = 1, claim-text features only), 5 pinned split seeds
   (50/50, stratified by template); pass iff for EVERY seed
   `accuracy − per-template-majority baseline ≤ 5 pp`.
2. Every applicable (template, perturbation) cell ≥ 20 claims or explicitly
   reasoned in the selection output (§11 allocation-table discipline).
3. Each of the three verdicts ≥ 20 occurrences in the total set.
4. Per-source `not_decidable` split: every source ≥ 20 or explicitly reasoned.
5. Verdict-function property tests against GT rows green (commit B gate).

Amendment C-1 (commit C; the pre-registered gate 1 FIRED on the first
committed manifest — recorded, not silently tuned): the observed excess over
the 5 pp margin (+19.6 pp on seed 11) decomposes entirely into the
`~badref` structural marker inside the claim text — the out-of-universe
marker that the lane spec itself mandates (§15.3 empty-aggregate form), not
template phrasing. With the marker normalized out of the NB features the
gate passes on all 5 seeds (max diff +1.4 pp; on the non-BAD_REF subset the
NB sits 3.4 pp BELOW the baseline). Gate 1 therefore evaluates
marker-normalized features; the marker-inclusive accuracy is printed
alongside in the check output, so the amendment stays checkable. The 5 pp
margin, seed set and all-seeds pass form are unchanged.
