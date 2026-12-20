# SejmBench

A reproducible, community-owned benchmark measuring how well LLMs understand
Polish parliamentary decision-making — starting from roll-call data.

**Status: public pilot (release `v0.5.0-pilot`).** Everything below this line
describes what is already in the repo. Nothing here is a promise.

## Public pilot report

Full report: [docs/public-report.md](docs/public-report.md). Every number is
computed from a committed scorecard by the committed scorer; no number is ever
hand-edited into a scorecard. Reproduction commands and artifact hashes: §9–§10
of the report.

**Scope.** SejmBench measures how well language models understand
parliamentary decisions from official roll-call voting records. It uses
official definitions only, it is apolitical, and it does not score rhetoric or
ideology — it asks whether a model can read the record correctly: who voted
how, and what the vote decided.

**What the pilot measures.** 52 frozen divisions (51 scored): six model rows
and two non-model baselines on the public set (metric version 0.3 — layer 0.1
winner accuracy, layer 0.2 cohesion MAE, pre-registered margin buckets), plus
one full-corpus layer-0.1 row (n = 66,104, basal-omni-1.0-ultra 0.9796
[0.977; 0.982], margin-macro 0.830, temporal post-cutoff 0.9384). Headline:
three rows beat the majority-class baseline by a ranked margin on public
accuracy (qwen4-35b-a3b 0.8627, jev-1.14.0 0.8039, qwen3.8-flash 0.7843 vs
0.7059); margin-macro reverses the top of the table (qwen4-35b first 0.854,
qwen4-max last 0.631 — below majority-class 0.738 and random 0.678). The
leaderboard table below carries the same eight public rows.

**Sample and exclusions.** 52 fixtures; 51 scored. Excluded:
`term6-s9-v13-election` (zero counters — 0 yes / 0 no / 0 abstain / 0 vote
records; marked ineligible for layers 0.1/0.2 in the manifest). Across all
six model rows and both baselines: 0 parse failures, 0 abstentions,
0 refusals, 0 missing files. Margin buckets: wide 27 · close 13 · narrow 10 ·
tie 1.

**Known limitations (explicit, not buried).** Report §7 has the full list:
contamination (roll-call records are public; every row declares training
cutoff `unknown`; the temporal split exists only on the full corpus — post
n = 1,917, 0.9384 vs pre 0.9808), small n (51 scored → CIs roughly ±10–12 pp;
margin buckets n = 13 / 10 / 1, all below the pre-registered minimum cell
count of 20 — reported, never ranked), ranking rule (a paired difference
whose 95% CI contains zero is not a ranking; several headline differences are
not ranked), floor not frontier (layers 0.1/0.2 are arithmetic on the
supplied record — the 0.9796 corpus number says the model can count the
record, not that it "understands the Sejm"), no composite score, one public
tie weighed as a full bucket in margin-macro, typed-API abstention reported
as n/a (a 0 MAE is never imputed), held-out v0.4 outcome lane (Basal re-run
−0.98 pp on re-scored GT — not fit to replace v0.3 and not in this release),
scope = terms 3–10 roll-call divisions only.

**Measured vs proposed vs roadmap** (report §8):

- **measured, in the report:** layer 0.1/0.2 public set (six model rows + two
  baselines); layer 0.1 full corpus (one model row + baselines, with temporal
  split and margin buckets); content-free layer-3 baseline bars.
- **proposal / not validated — no numbers may be quoted:** layer 1 vote-type
  dictionary (v0.1.1-draft, coding in progress: agent coding (Mistral Vibe)
  pass 1 coded 200/200, code-vs-pass1 kappa 0.9409, pass 2 eligible
  2026-12-27 — `docs/layer1-agreement-report.md`); layer 2 coalition time
  series (spec stage); layer 3 predictive backtest as a model task (protocol
  + baselines only, no model row); claim-verification lane `claimverify/0.1`
  (synthetic-template fixtures only); counterfactual input-reliance spike
  (perturbation pipeline + Lean spec only); v0.4 outcome lane (held out);
  Senat mirror (suspended).
- **roadmap:** freeze layer-1 dictionary after both coding passes and the
  agreement report → leakage check; layer-2 spec; first layer-3 model row
  against the frozen `carry_last` / `kNN` bars; new model releases evaluated
  against the frozen prompt within the same metric version.

---

## Why this benchmark

Benchmarks for Polish are scarce and tend to degrade into trivia (who was
minister when, what year was the constitution adopted). Trivia is gradeable but
measures memorization, not understanding.

SejmBench starts where understanding is actually testable: **how did the Sejm
vote, and who voted how**. The data is official, structured, and free
([Sejm API](https://api.sejm.gov.pl)), and the tasks have unambiguous,
mechanically gradeable answers:

| Layer | Task | Status |
|---|---|---|
| 0.1 | Winner of a division (seed rule) | **in repo (v0.2)** |
| 0.2 | Per-club cohesion (yes_share, polarization) | **in repo (v0.2)** |
| 1 | Vote-type awareness (nominal vs procedural vs election) | spec stage |
| 2 | Coalition structure over time (rolling pairwise affinity) | spec stage |
| 3 | Prediction backtest: train on history ≤ T, predict division T+1 | spec stage |
| 4 | Cross-institution: local councils (see below) | spec stage |

Layers 0.1 and 0.2 are computation on the provided record — the answer is
derivable from the input alone (CODEBOOK section 9). Expect saturation there:
they are the calibration floor, not the comprehension frontier.

The endgame is layer 3: a **predictive backtest**. A model gets the full voting
history up to a date and must predict the next division — seat by seat, or
club by club. That is the same evaluation philosophy Radoskop applies to
municipal councils: resolutions are treated as decisions that can be scored
after the fact, so decision-making quality becomes measurable instead of
narrated. SejmBench ports that idea from city councils to the Sejm.

Prior-art review behind this design (arXiv, 2026-10-24):
[docs/RESEARCH-DECISION-SYSTEMS.md](docs/RESEARCH-DECISION-SYSTEMS.md) —
roll-call vote prediction with LLMs, ideal-point estimation, agent-based
legislative simulation, and the benchmark gap this repo fills.

## What is in the repo (v0.2 baseline — see Version axes for current)

- `GOVERNANCE.md`, `DATA_LICENSE.md` — errata policy, conflict of interest,
  data licence and provenance; `SECURITY.md`, `docs/errata.md`, `CITATION.cff`.
- `layer1_dictionary.json` + `layer1_classify.py` — layer-1 vote-type
  dictionary (DRAFT, issue #2): deterministic mapping from official
  description strings; coverage in `docs/layer1-coverage.md`.
- `fixtures/` — 52 real divisions from the official Sejm API, stratified per
  CODEBOOK section 11 (sha256 + provenance pins in `fixtures/manifest.json`,
  committed selection list in `fixtures/selection.json`):
  - `term10-s1-v2-landslide.json` — v0.2 anchor: resolution on the number of
    Deputy Marshals, 458:0 (2023-11-13). Every club unanimous: the
    trivially-easy anchor case.
  - `term10-s6-v14-tight.json` — v0.2 anchor: third reading, amendment to the
    Pharmaceutical Law, **224:196** (2024-02-22). Coalition holds at 100%
    except PSL-TD (24 yes / 7 no); PiS votes 170 no + 1 abstention; 37 MPs
    absent. Overall polarization 0.9284 on the 0-1 scale.
  - 46 seeded samples across margin strata (unanimous / edge / narrow /
    comfortable / landslide) and terms 3–10, plus 4 curated edge cases
    (a real tie; a zero-counter division excluded from layers 0.1/0.2; two
    club-split cases — splinter co-present with its parent — from the
    club-identity registry).
- `docs/club-identity.json` — per-term registry of every raw API club label
  (terms 3–10): canonical id, relay/alias/split relations with MP-overlap
  evidence, validity dates; `docs/club-identity-membership.json.gz` +
  `docs/club-identity-report.md` are the evidence chain (issue #1).
- `seed_rule.py` — the v0.2 metric: winner determination + per-track cohesion.
  Fully specified in `CODEBOOK.md`.
- `tests/` — unit tests (synthetic hand-computed divisions, the layer-1
  dictionary, the fixture checker, the club-identity registry) + a
  self-consistency test on the real fixture: tallies recomputed from vote
  records must reconstruct the API headline counts exactly.
- `scripts/fetch_fixtures.py` — reproduces the fixtures from the live API.
- `scripts/verify_fixtures.py` — checks fixture integrity against the manifest.

```
$ python -m pytest tests/ -q
348 passed, 1 skipped
$ python scripts/verify_fixtures.py
OK fixtures/term10-s1-v2-landslide.json 538f9709c664
OK fixtures/term10-s6-v14-tight.json  1fd2601aeef2
… (52 fixtures total)
```

## How to participate (agent track)

1. Read `CODEBOOK.md` (the frozen v0.2 spec + reference prompt).
2. Run your model with the reference prompt on each fixture
   (`temperature=0`, JSON-only answer), saving the AGENTS.md files.
3. Score offline with the harness (deterministic, no network):
   `python scripts/sejmbench.py score --submission results/<model>-<date>/ --set public --out results/<model>-<date>.scorecard.json`
4. Open a PR with the per-fixture result files **and the scorecard**.
5. CI rescores from the raw responses and validates schema, set hash, prompt
   hash and metric version — any mismatch fails the PR. Accepted scorecards
   feed `results/leaderboard.jsonl` and the table below; values are never
   hand-edited. Parse rules and aggregation semantics:
   [docs/scorecard-schema.md](docs/scorecard-schema.md).

Layer 0.1 headline accuracy: winner exact match against the seed rule;
abstain, parse failure, refusal and a missing file all count as incorrect.
Layer 0.2: per-track `yes_share` / polarization MAE against the seed rule,
over items with a valid parsed answer. No network access during evaluation.

Human track: the same fixtures, same scorecard, no prompt template —
tell us your numbers, we are curious too.

<!-- LEADERBOARD:START -->
Only rows reproducible from accepted scorecards in `results/`; generated by
`python scripts/sejmbench.py leaderboard`, never hand-edited. `\*` = non-model
baseline. Layer-1 rows appear only after the §10 dictionary freezes.
Prediction-backtest numbers live in `results/backtest-*.md` and are never
merged with these rows.

| model | set | n | accuracy (95% CI) | close-division acc (95% CI) | margin-macro | yes_share MAE (95% CI) | polarization MAE (95% CI) | scorecard |
|---|---|---|---|---|---|---|---|---|
| baseline:majority-class\* | public | 51 | 0.7059 [0.5714, 0.8367] | 0.5385 [0.3077, 0.7692] | 0.7383 | 0.4019 [0.3296, 0.4740] | 0.1112 [0.0812, 0.1438] | [results/baseline-majority-class-public.scorecard.json](results/baseline-majority-class-public.scorecard.json) |
| baseline:random\* | public | 51 | 0.5686 [0.4314, 0.7021] | 0.6923 [0.4615, 0.9231] | 0.6777 | 0.4435 [0.4125, 0.4737] | 0.4294 [0.3962, 0.4626] | [results/baseline-random-public.scorecard.json](results/baseline-random-public.scorecard.json) |
| bielik-minitron-7b-v3.0-instruct GGUF Q4_K_M (llama.cpp CPU, spark-27b7) | public | 51 | 0.7451 [0.6200, 0.8627] | 0.5385 [0.3077, 0.7692] | 0.7568 | 0.4014 [0.3616, 0.4439] | 0.4751 [0.4307, 0.5186] | [results/qwencloud-probe-2026-12-08/SCORECARD-bielik-minitron-public.json](results/qwencloud-probe-2026-12-08/SCORECARD-bielik-minitron-public.json) |
| jev-latest (typesafe systemone, API) | public | 51 | 0.8039 [0.6863, 0.9167] | 0.5385 [0.3077, 0.7692] | 0.7846 | n/a | n/a | [results/qwencloud-probe-2026-12-08/SCORECARD-jev-public.json](results/qwencloud-probe-2026-12-08/SCORECARD-jev-public.json) |
| qwen4-35b-a3b (QwenCloud, API) | public | 51 | 0.8627 [0.7636, 0.9444] | 0.6154 [0.3846, 0.8462] | 0.8538 | 0.0227 [0.0143, 0.0334] | 0.1143 [0.0774, 0.1589] | [results/qwencloud-probe-2026-12-08/SCORECARD-qwen4-35b-public.json](results/qwencloud-probe-2026-12-08/SCORECARD-qwen4-35b-public.json) |
| qwen3.6-35b-a3b (QwenCloud, API) | public | 51 | 0.7647 [0.6415, 0.8800] | 0.5385 [0.3077, 0.7692] | 0.7661 | 0.0864 [0.0578, 0.1224] | 0.2294 [0.1704, 0.2954] | [results/qwencloud-probe-2026-12-08/SCORECARD-qwenprobe-qwen36-35b-a3b-public.json](results/qwencloud-probe-2026-12-08/SCORECARD-qwenprobe-qwen36-35b-a3b-public.json) |
| qwen3.8-flash (QwenCloud, API) | public | 51 | 0.7843 [0.6667, 0.9000] | 0.5385 [0.3077, 0.7692] | 0.7754 | 0.1307 [0.0909, 0.1742] | 0.4495 [0.3537, 0.5475] | [results/qwencloud-probe-2026-12-08/SCORECARD-qwenprobe-qwen38-flash-public.json](results/qwencloud-probe-2026-12-08/SCORECARD-qwenprobe-qwen38-flash-public.json) |
| qwen4-max (QwenCloud, API) | public | 51 | 0.8824 [0.7885, 0.9608] | 0.9231 [0.7692, 1.0000] | 0.6308 | 0.0606 [0.0420, 0.0818] | 0.0851 [0.0606, 0.1119] | [results/qwencloud-probe-2026-12-08/SCORECARD-qwenprobe-qwen4-max-public.json](results/qwencloud-probe-2026-12-08/SCORECARD-qwenprobe-qwen4-max-public.json) |
<!-- LEADERBOARD:END -->

## Principles

1. **Official sources only.** Every number traces to api.sejm.gov.pl or the
   published voting record. Every fixture carries its sha256.
2. **Definitions before results.** Every metric has a written, frozen
   definition in `CODEBOOK.md` before anyone submits a score. Changes are
   versioned; scores are never compared across metric versions.
3. **No trivia, ever.** If a task can be solved by retrieval, it does not
   belong here.
4. **"Yes" and "on what" — not "against".** The benchmark measures positions,
   not teams. Framing follows that.
5. **Small and frozen beats big and moving.** Two pinned fixtures today are
   worth more than a planned thousand tomorrow.

## Known real-world wrinkles (documented, not hidden)

- **Club labels are not stable within a term.** Between our two fixtures
  (Nov 2023 → Feb 2024) the API label changed `Nowa_Lewica` → `Lewica`,
  `PSL` → `PSL-TD`, `Polska2050` → `Polska2050-TD`. Cross-division cohesion
  therefore needs a canonical club mapping — that is a v0.3 work item, and it
  is exactly the kind of boring detail that decides whether a benchmark is
  trustworthy.
- `inni` grouping (clubs with < 5 vote records) is scored out but tallied, so
  the reconstruction invariant still holds exactly.
- Absences are not moral failures; they are data. Layer 1 will need to treat
  a 4 a.m. procedural vote differently from a third reading.

## Roadmap (in order, each gate unlocks the next)

- **v0.5 (this pilot)** — public set + full-corpus layer 0.1 row, baselines,
  public pilot report: [docs/public-report.md](docs/public-report.md) §8.
- **next** — freeze the layer-1 dictionary (after both coding passes and the
  agreement report) → leakage check; layer-2 spec; first model row on the
  prediction backtest against the frozen `carry_last` / `kNN` bars.
- **later** — the prediction backtest as a model task: history ≤ T in,
  division T+1 predicted, scored against the actual roll-call. This is the
  layer with real teeth: it is uncheatable by retrieval and directly
  comparable to Radoskop's backtesting of municipal resolutions; then port
  the same machinery to municipal councils (Radoskop's home turf: 16k+
  councils, curated roll-calls where available).

## License and governance

Code: MIT. Data: official public records of the Sejm of the Republic of
Poland — the MIT licence of this repository covers code, not data; see
[DATA_LICENSE.md](DATA_LICENSE.md). Project rules (errata policy, conflict
of interest, appeals) live in [GOVERNANCE.md](GOVERNANCE.md).

---

## Public dataset

The complete Sejm roll-call mirror produced by the pipeline below is published at:

**https://huggingface.co/datasets/patrykorwat/sejm-votings**

| config | rows | content |
|---|---|---|
| `votes` | 30,511,109 | individual votes per MP |
| `votings` | 66,427 | divisions with counts, majority, dates |
| `sittings` | 1,541 | sitting days with vote counts |
| `druki` | 21,498 | Sejm prints metadata + attachment urls |
| `druk_texts` | 40,516 | extracted print texts (99.9%) |

Provenance (sha256, per-row `source_url`, license) lives in the dataset card.
Source: official [Sejm API](https://api.sejm.gov.pl) only; nothing derived is added.

## Version axes

Four versions move independently. Cite the metric version with every score;
when in doubt, cite the scorecard hash (sha256 of the scorecard file as
accepted by CI; schema in issue #4).

| axis | where | current |
|---|---|---|
| benchmark (contract) | `CODEBOOK.md` | v0.4 |
| metric | `CODEBOOK.md` | v0.4 |
| dataset | HF dataset card | v0.4.0 |
| fixture set | `CODEBOOK.md` §11 | v0.3.1 |
| pipeline / harness | `VERSION` | 0.9.2 |
| scorecard schema | `docs/scorecard-schema.md` | 1.4 |
| release | git tags | [v0.5.0-pilot](https://github.com/radoskoppl/sejmbench/releases/tag/v0.5.0-pilot) |

## Contamination policy

Sejm voting records are public and may be in model training data. A hidden
holdout can prevent tuning on the exact published items, but it cannot prove
that a model never saw the underlying records. The primary contamination
control is a **temporal holdout** (divisions newer than a model's declared
training cutoff); scorecards carry the evaluation date and the declared
cutoff (`unknown` when unverifiable). SejmBench never certifies a model as
"uncontaminated". See issue #5.
The split is frozen and scripted (CODEBOOK §9): cutoff 2026-01-01, post =
official sitting date after the cutoff. The committed post-cutoff ID lists
live in `docs/population/`, and corpus scorecards carry a `temporal_split`
block reporting per-subset results.

## Pipeline tooling (`scripts/`)

Operator scripts that regenerate or extend the mirror. They default to the
owner's ATX layout (`~/sejm-dump`, `~/.hf-token`) — adjust paths when running elsewhere.

| script | role |
|---|---|
| `dump_sejm_hf.py` | resumable dump: raw gz snapshots, votings/votes JSONL, sha256 manifest, Hub push |
| `build_extra.py` | rebuild `votings` with full fields, build `sittings` |
| `build_druki.py` | build `druki` from the `/prints` endpoint |
| `download_druki.py` | threaded, resumable attachment downloader |
| `extract_druki.py` | text extraction: pdftotext / python-docx / striprtf / odfpy |
| `fix_docs.py` | `.doc` backfill via catdoc |
| `push_druk.py` | schema-forced push helper |
| `run_druki.sh` | supervisor loop (restart-on-failure, resumable) |
