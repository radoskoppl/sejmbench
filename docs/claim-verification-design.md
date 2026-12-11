# Design note — issue #3 phase 1: registry-grounded claim verification, synthetic templates

Status: v2 — independent judge review applied (ACCEPT-WITH-FIXES; 4×P1 and 6×P2 resolved in this revision, see §11). Pre-implementation, per spike rule.
Ticket: radoskoppl/sejmbench#3. Repo pin at design time: sejmbench `b16eae4` (origin/main, 2026-12-11).

## 0. Scope decision recorded first

Issue #3 marks itself "POST-LAUNCH SPIKE. Starts only after the public scoring path (#4) is stable and a few verified evaluations exist." Both conditions hold on the repo:

- #4 (deterministic offline scoring harness) closed 2026-10-29; the scorer, schema CI and scorecard pipeline are in active use (schema 1.4, v0.4 outcome contract).
- Verified evaluations exist: committed scorecards for basal 9A/9B/9C/M2, baselines (majority-class / random), the cross-model eval results page (2026-12-08, commit `bf3a5c5`), and the calib control set.

Per judge P3-5 these are assertions from inspection, not checks: step 0 of implementation re-verifies both against the live repo (issue states + `results/` inventory) and records the result in the implementation PR.

The public-release gate is a separate ticket (#6) and is NOT a precondition for phase 1: phase 1 produces data, code and CI checks only — no published rows, no leaderboard changes, no announcement. This reading is taken from the issue text itself, not invented.

## 1. Phase 1 scope (and deliberate non-goals)

IN SCOPE — synthetic claims only:

1. A claim-template set over the pinned registry-derived ground-truth stream, with a finite perturbation algebra.
2. A deterministic generator: `(template, perturbation, source row) -> claim` where each claim ships with its structured form, its lane input block, and a code-computed verdict.
3. Verdict enum, input spec and verdict functions frozen in CODEBOOK (new section) BEFORE any fixture manifest exists (see §10 for the commit order that makes this literal).
4. Fixture manifest with sha256 + provenance per item; balance report (verdicts × templates × perturbations, incl. the applicability matrix of §5).
5. A leakage check run in CI: the claim text alone must not predict the verdict above the trivial (per-template majority) baseline, per the pre-registered predictor and pass rule of §6.
6. Scorecard-schema extension reserving Track A / Track B as separated lanes (no scores produced yet).

OUT OF SCOPE (phase 2+, listed so the boundary is explicit):

- Natural-language claims from stenograms, licence/PII audit for them (issue AC 5 — phase 2; nothing in phase 1 introduces new third-party text: claims are generated strings over already-committed data).
- Track B tool-using harness and its runner.
- Any model evaluation on the claim set; any leaderboard row.
- Layer-1 dictionary freeze (issue #2) — untouched; claim-verification is a new lane, not layer 1, and this note does not modify §10.

## 2. Substrate and provenance chain

The only machine-readable registry derivative committed in-repo with full coverage is the GT stream: `docs/population/gt-full.jsonl.gz` (66,104 rows, schema `sejmbench.metric/0.3`), built by the committed corpus-GT tooling from the pinned mirror snapshot. Per row it carries: division identity (term/sitting/votingNumber/title/date), headline counters via `margin_all`/`n_active`, the seed-rule block, and per-track `YES/NO/ABSTAIN/ABSENT/NO_VOTE` tallies for every club with ≥ 5 vote records plus the `inni` aggregate.

Phase-1 rule: **claims, verdicts and lane inputs are derived only from the pinned GT stream.** The verdict is a pure function `verdict(structured_claim, lane_input)` where `lane_input` is itself derived from the same GT row by committed code — no network, no re-fetch, no human label. Chain of custody pinned in the manifest header:

- `sha256(docs/population/gt-full.jsonl.gz)` at generation time,
- mirror dataset version recorded in the existing population bookkeeping,
- generator commit, full generator CLI argv, and the run-level seed.

Every claim's manifest entry additionally carries `input_digest` = sha256 of its lane-input block (§7), so the exact bytes the model would see are pinned per claim, not reconstructed.

Validity argument (issue "Construct"): ground truth is computed from pinned registry data by code — the same discipline as every existing sejmbench GT artifact; no annotation step is introduced anywhere in phase 1.

Known limitations, stated up front: (a) the GT stream is a derivative of the mirror, not the live API — the same substrate every existing scorecard used; phase 1 inherits it and does not re-verify against the live API. The manifest records explicitly that `verify_provenance.py` is NOT run for claim-verify fixtures (judge P3-6): the sha256 pin chain above is the provenance mechanism for this lane. (b) The pin chain dies quietly if the GT stream regenerates with different values and the manifest is not refreshed — the CI pin check (sha256) is what makes staleness loud.

## 3. Claim templates v0.1

Every template is `(id, structured form, NL rendering, verdict function)`. The structured form — not the NL string — is the object the verdict function consumes; the NL rendering is generated from the structured form by a fixed, template-local serializer. Initial set, kept small on purpose:

| id | structured form (schematic) | verdict |
|---|---|---|
| `OUTCOME` | `(div, claimed_outcome ∈ {YES, NO, TIE})` | supported iff claimed == GT outcome (`margin_all` sign, §14) |
| `CLUB_POLARITY` | `(div, club, claimed_polarity ∈ {yes, no})` | per `tracks[club]`: supported iff sign(YES−NO) matches; refuted iff opposite; not_decidable per §4 (incl. exact ties, judge P2-2) |
| `CLUB_COUNT` | `(div, club, claimed_active_n, tolerance)` | supported iff `|claimed − n_active(club)| ≤ tolerance`; refuted otherwise; not_decidable per §4 |
| `CLUB_ABSDIFF` | `(div, club, relation)` | `relation` comes from the frozen finite set `R = {ABSTAIN > YES, ABSTAIN > NO, ABSTAIN > 0}` (judge P3-4: no schematic relations ship); verdict per the track tallies, not_decidable per §4 |

Verdict functions are total over `(template, structured form, lane input)`; the CODEBOOK section states each function extensionally (a table, not prose).

Explicit non-template (phase 1): anything requiring per-MP records or the membership snapshot (`club-identity-membership.json.gz`) — that data is committed but pulling it in multiplies the provenance surface for no phase-1 need.

## 4. The `not_decidable` verdict — defined before it can be gamed

`not_decidable` is reserved for claims whose verdict is not determined by the lane input (§7), generated (never hand-picked) in exactly three situations:

1. `CLUB_*` claims aimed at a club with < 5 vote records in that division (no track row in the lane input; only the `inni` aggregate exists, which does not identify clubs).
2. A division reference absent from the GT stream (out-of-universe id) — generated only by the explicit `BAD_REF` perturbation, never as a fallback; lane input = empty aggregate + explicit out-of-universe marker (judge P2-3).
3. `CLUB_POLARITY` aimed at a track with `YES == NO` (exact tie): neither polarity is supported, and inventing a fourth verdict for a phase-1 edge is refused; the claim is not decidable as posed (judge P2-2).

No other source of `not_decidable` exists; the balance report must show the per-source split, so the third verdict cannot silently become a dump for awkward cases.

## 5. Perturbation algebra

Per template, perturbations map a true structured form to a variant; the verdict is always recomputed by code from the variant (never inherited from the source claim):

- `NONE` (verbatim claim),
- `FLIP` (negate the polarity/outcome),
- `CLUB_SWAP` (replace club with another club from the same division's track map — drawn deterministically from the row, seeded),
- `COUNT_OFF` (±k on a count claim, k drawn from a fixed seeded set),
- `CROSS_DIV` (pair the claim's predicate with a different division's row),
- `BAD_REF` (see §4).

Applicability matrix (judge P2-4) — fixed at design time; `–` = not applicable, no empty-cell reason needed for `–` cells, only for applicable-but-empty ones:

|            | NONE | FLIP | CLUB_SWAP | COUNT_OFF | CROSS_DIV | BAD_REF |
|---|---|---|---|---|---|---|
| `OUTCOME` | ✓ | ✓ | – | – | ✓ | ✓ |
| `CLUB_POLARITY` | ✓ | ✓ | ✓ | – | ✓ | ✓ |
| `CLUB_COUNT` | ✓ | – | ✓ | ✓ | ✓ | ✓ |
| `CLUB_ABSDIFF` | ✓ | ✓ | ✓ | – | ✓ | ✓ |

Verdict distribution expectations, stated per the judge's correction (P2-1): `FLIP` on a `supported` source deterministically yields `refuted` (and vice versa), so refuted mass does NOT depend on `CROSS_DIV` alone; `CLUB_SWAP` and `COUNT_OFF` also vary by row. The balance report states the observed per-(template, perturbation) verdict distribution against these expectations.

Rule: every applicable (template, perturbation) cell must be non-empty or carry an explicit empty-cell reason in the selection output — same discipline as CODEBOOK §11's allocation table.

## 6. Leakage check (CI) — fully pre-registered

Predictor (judge P1-3): multinomial naive Bayes over hashed surface-token counts (pure stdlib implementation, Laplace smoothing α = 1, no sklearn dependency), features = claim text tokens only (no division data, no registry, no template id one-hot beyond what the tokens carry).

Protocol: 5 pinned split seeds (50/50 split, stratified by template); for each seed, fit on one half, accuracy on the other. Baseline: per-template majority class on the same split. Pass rule: for EVERY seed, `accuracy − baseline ≤ 5 pp` (the 5 pp margin is the convention frozen in v1; the all-seeds form replaces the single-split form the judge flagged as variance-free). Split seeds are committed constants in the check script.

What it protects: the benchmark must not be winnable by reading the template phrasing. Implementation mirrors the existing `scripts/leakage_check.py` / `cf_leakage_check.py` pattern and runs in CI on the committed manifest.

## 7. Lane schema (Track A / Track B)

New lane id `claimverify`, schema version `0.1`, documented in `docs/scorecard-schema.md` in the freeze commit (see §10; judge P2-5):

- `track_a`: no tools; input = claim NL text + the per-division **GT-aggregate block**: headline counters (`margin_all`, `n_active`), the seed-rule outcome, and the per-track tally table exactly as it stands in the GT row — NOT the raw vote records (judge P1-1: the lane input is the same artifact the verdict function consumes, so `not_decidable` is genuinely under-determined from the input and the gold label is never wrong relative to what the model sees). The answer is derivable from the input alone — the §9.1 analog holds by construction. `BAD_REF` rows carry the empty-aggregate form (§4).
- `track_b`: tools allowed, free lookup; always reported as a separate lane; never mixed into one score with track A (§8 rule 4 discipline, no composite).
- Hidden from the model: gold verdict, structured form, generator seed. Visible: exactly the lane input above. Frozen in the CODEBOOK section in the same commit (§9.2 requirement).

No score is produced in phase 1; the schema lands so that phase-2 submissions have a target and track A/B separation (issue AC 6) is structural, not conventional.

## 8. Acceptance criteria mapping (phase 1 slice of #3) + numeric gates

| #3 AC | phase-1 artifact |
|---|---|
| Template set + perturbation rules; verdict by code | §3 + §5 + generator module + unit tests (verdict functions property-tested against GT rows) |
| Fixture manifest, sha256 + provenance | manifest header (§2) + per-claim rows with `input_digest` |
| Balance of verdicts / perturbations | generated report: per-(template, perturbation, verdict) counts + per-source `not_decidable` split + applicability matrix realization |
| Leakage test | §6 CI job, pre-registered predictor and pass rule |
| Licence / personal-data note | trivial in phase 1: generated strings over already-published API-derived data; note states exactly that, and that `verify_provenance.py` is not run for this lane (§2); phase 2 re-opens it for stenogram text |
| Track A/B separation | §7 schema |
| Go/no-go decision doc | phase 2 (needs first evaluated runs); its criteria are fixed NOW (judge P1-4): (i) leakage pass per §6; (ii) every applicable (template, perturbation) cell ≥ 20 claims or explicitly reasoned (CODEBOOK §8 rule 3, adopted here as the cell minimum); (iii) each of the three verdicts ≥ 20 occurrences in the total set; (iv) the per-source `not_decidable` split reported with every source either ≥ 20 or explicitly reasoned; (v) verdict-function property tests green |

## 9. Risks / hidden assumptions, stated

1. GT-aggregate substrate means club-level claims below the 5-record threshold default to `not_decidable` — the third verdict's population is structural, not empirical; if its share ends up negligible, the enum still stands (it is honest), but the balance report must say so.
2. Refuted mass comes from `FLIP` (deterministic on supported sources) as well as `CROSS_DIV`/`CLUB_SWAP`/`COUNT_OFF` (row-dependent) — corrected per judge P2-1; the balance report is checked against the §5 expectations, not against a single-perturbation story.
3. The 5 pp leakage margin and the all-seeds pass form are conventions, frozen before any data exists to avoid post-hoc tuning.
4. Club labels are taken verbatim (CODEBOOK §1); canonicalization via `club-identity.json` is a reporting concern and deliberately not in the verdict path for phase 1 — a `CLUB_SWAP` across an alias boundary would otherwise silently depend on registry curation.
5. The GT stream is not re-verified against the live API in this lane (§2); the pin chain + CI sha256 check is the compensating control, and its failure mode (stale manifest) is loud by construction.

## 10. Implementation order after this note (commit granularity fixed, judge P1-2 / P2-5)

0. Re-verify the §0 gate conditions against the live repo; record in the PR (judge P3-5).
1. Commit A — freeze: CODEBOOK section (verdict enum + per-template verdict functions extensional + lane input spec + hidden/visible fields + §4 sources + §8 numeric gates) and the `docs/scorecard-schema.md` lane extension. Nothing else in A.
2. Commit B — generator + verdict unit/property tests (suite-green; no fixtures yet).
3. Commit C — manifest + balance report + leakage CI check (fixtures "ship" at C; the freeze of A predates any manifest byte, so §1 item 3 holds literally).

Each commit suite-green. No model runs in this phase.

## 11. Judge review record

Independent review (Mistral Vibe via `vibe-judge`, single-shot, 2026-12-11): **ACCEPT-WITH-FIXES** — 4×P1, 6×P2, 6×P3 (3 positive recognitions). Disposition: all P1 resolved in this revision (lane-input/verdict coherence §7+§4, freeze-before-fixtures ordering §10, named leakage predictor + multi-seed pass rule §6, numeric go/no-go gates §8); P2 resolved (CROSS_DIV correction §5, tie handling §4(3), lane-input artifact pinning §2, applicability matrix §5, commit granularity §10, seed/argv in manifest header §2); P3-4 relation set frozen (§3), P3-5 gate re-verification step 0 (§0, §10), P3-6 provenance-note disposition recorded (§2). P3-1/2/3 were positive recognitions, no action.
