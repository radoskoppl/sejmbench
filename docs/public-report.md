# SejmBench — public pilot report

> **Status: published (owner-approved 2026-12-20, issue #6).** Every number
> below is computed from a committed scorecard by the committed scorer; no
> number is ever hand-edited into a scorecard. Reproduction commands and
> artifact hashes: §9–§10.

SejmBench measures how well language models understand parliamentary
decisions from official roll-call voting records. It uses official definitions
only, it is apolitical, and it does not score rhetoric or ideology — it asks
whether a model can read the record correctly: who voted how, and what the
vote decided.

---

## 1. What this release is — and is not

- **It is a pilot.** 52 frozen divisions (51 scored), one full-corpus
  evaluation of a single model, deterministic offline scoring, and a CI gate
  that rescores every committed row from its raw responses.
- **It is not a model-quality leaderboard.** Layers 0.1 (winner) and 0.2
  (per-club cohesion) are computation-on-the-given-record: the answer is
  derivable from the prompt alone. That makes them the calibration floor, not
  the comprehension frontier. Expect saturation. The layer with teeth — the
  predictive backtest (history ≤ T → predict division T+1) — has frozen
  baselines but no model row yet (§5, §8).
- **No number in this report compares across metric versions or task layers**
  (CODEBOOK §8 rule 4). The v0.3 contract is used by every row in §3–§4; the
  v0.4 outcome lane is held out (§7).

## 2. Release provenance

| axis | value |
|---|---|
| repository commit | the commit tagged `v0.5.0-pilot` (the release tag is applied to the commit that carries this report); report text frozen at that commit, first written against `1c0e7d4` |
| benchmark contract | CODEBOOK v0.4 (repo). Rows below carry `benchmark_version` 0.3 — the §14 outcome contract is additive and held out |
| metric version | **0.3** for every row in §3–§4 (never mixed with v0.4) |
| fixture set | v0.3.1 — 52 fixtures, 51 scored; set hash `1c9bd94a557c05a36ca5b7b5a67bf5ed45b018e0894ec47ef420840beb9afcdd` |
| full-corpus population | n = 66,104 · ids sha256 `0b814f62c1fbc76d015bff4bea4e5446682058a2a740f972a6eaf20e67896994` · GT sha256 `bdc320baed872ed987fe959f704ad4ee088c9db30036b795bb7c97e4ea774964` · post-cutoff ids sha256 `cdda3be5d1cad66a1742a24ae86270f3b05addcd768b3a23fc0e9037043cba82` |
| scorer / harness | 0.9.2 (`VERSION`), scorecard schema 1.4. Model rows built under harness 0.9.2; public baselines under 0.9.0; corpus 9B card under 0.8.0 — `rescore-check` reproduces every committed number under the current harness |
| reference prompt | v0.3, sha256 `75dca1f188e01cfe041b269ce83700cf29af1b3dd9d2cacebf9bda38ce9dbf91` (public rows); corpus variant `e165643d6e230dc8e9a0831cd8fddd83c7fce50ebb02411b0a44b54886200ffd` (9B) |
| dataset | HF `patrykorwat/sejm-votings` v0.4.0 — 30,511,109 votes · 66,427 divisions · 1,541 sittings · 21,498 druki · 40,516 druki texts |
| CI | both jobs green on the release commit (check-runs on the tagged SHA) |

## 3. Measured — public set (52 fixtures, 51 scored)

**Sample.** 52 fixtures; **51 scored**. Excluded: `term6-s9-v13-election`
(zero counters — 0 yes / 0 no / 0 abstain / 0 vote records; marked ineligible
for layers 0.1/0.2 in the manifest). Across all six model rows and both
baselines: 0 parse failures, 0 abstentions, 0 refusals, 0 missing files.
Margin buckets (CODEBOOK §13, m = \|yes − no\| over API headline counts):
wide (m ≥ 51) 27 · close (6–50) 13 · narrow (1–5) 10 · tie (m = 0) 1.

| row | accuracy (95% CI) | close acc | margin-macro | yes-share MAE (95% CI) | polarization MAE (95% CI) | eval date |
|---|---|---|---|---|---|---|
| qwen4-max (QwenCloud) | 0.8824 [0.788; 0.961] | 0.923 | 0.631 | 0.0606 [0.042; 0.082] | 0.0851 [0.061; 0.112] | 2026-12-08 |
| qwen4-35b-a3b (QwenCloud) | 0.8627 [0.764; 0.944] | 0.615 | 0.854 | 0.0227 [0.014; 0.033] | 0.1143 [0.077; 0.159] | 2026-12-08 |
| jev-1.14.0 (typesafe systemone, hosted API) | 0.8039 [0.686; 0.917] | 0.538 | 0.785 | n/a | n/a | 2026-12-07 |
| qwen3.8-flash (QwenCloud) | 0.7843 [0.667; 0.900] | 0.538 | 0.775 | 0.1307 [0.091; 0.174] | 0.4495 [0.354; 0.547] | 2026-12-08 |
| qwen3.6-35b-a3b (QwenCloud) | 0.7647 [0.642; 0.880] | 0.538 | 0.766 | 0.0864 [0.058; 0.122] | 0.2294 [0.170; 0.295] | 2026-12-08 |
| bielik-minitron-7b-v3.0-instruct (GGUF Q4_K_M, local CPU) | 0.7451 [0.620; 0.863] | 0.538 | 0.757 | 0.4014 [0.362; 0.444] | 0.4751 [0.431; 0.519] | 2026-12-07 |
| baseline:majority-class\* | 0.7059 [0.571; 0.837] | 0.538 | 0.738 | 0.4019 [0.330; 0.474] | 0.1112 [0.081; 0.144] | 2026-10-28 |
| baseline:random\* | 0.5686 [0.431; 0.702] | 0.692 | 0.678 | 0.4435 [0.413; 0.474] | 0.4294 [0.396; 0.463] | 2026-10-28 |

\* non-model baseline (deterministic harness), not an LLM submission.

**What the table actually says.**

1. **Three rows beat the majority-class baseline by a ranked margin on
   overall accuracy: qwen4-35b-a3b (+15.7 pp [4.1; +27.8]), jev-1.14.0
   (+9.8 pp [2.0; +18.4]) and qwen3.8-flash (+7.8 pp [1.9; +15.7]).**
   qwen4-max has the highest point estimate but its +17.6 pp over the
   baseline has CI [0.0; +34.5] — includes zero, **not ranked**; qwen3.6-35b
   (+5.9 pp [0.0; +12.7]) and bielik (+3.9 pp [0.0; +9.4]) also have CIs
   touching zero. qwen4-max vs qwen4-35b is not ranked either
   (+2.0 pp [−11.1; +14.6]).
2. **margin-macro reverses the top of the table.** The equal-weight mean over
   the four pre-registered buckets puts qwen4-35b first (0.854) and
   **qwen4-max last (0.631) — below the majority-class baseline (0.738) and
   even below random (0.678)**. The reason is visible in the buckets: qwen4-max
   leads on *close* divisions (0.923 of 13) but missed the single tie (0/1)
   and got 6/10 narrow. Overall accuracy rewards counting at large margins;
   margin-macro does not let one bucket hide the others.
3. **Layer 0.2 is mostly parity with the naive baseline.** On polarization MAE
   no model has a ranked edge over majority-class: qwen4-max has the best
   point estimate (0.0851 vs baseline 0.1112) but the paired diff is −0.026
   with CI [−0.063; +0.011], not ranked; qwen4-35b is at parity (0.1143 vs
   0.1112, diff +0.003 [−0.035; +0.045]). On yes-share MAE the picture is
   different: four rows beat the baseline by a ranked margin — qwen4-35b
   0.0227, qwen4-max 0.0606, qwen3.6-35b-a3b 0.0864, qwen3.8-flash 0.1307 vs
   baseline 0.4019; bielik is at parity (0.4014, diff −0.0005, not ranked).
4. **The typed engine abstains on cohesion.** jev-1.14.0 answers the winner
   task (binary output) and emits `tracks_abstained` on every item for layer
   0.2: MAE is **n/a**, not zero. On layer 0.1 it is statistically
   indistinguishable from qwen4-35b (−5.9 pp [−16.0; +3.8]) and from the local
   7B (bielik: +5.9 pp [0.0; +13.2], CI touches zero — not ranked).
5. **Cost.** Recorded cost for the 52-fixture pass: qwen4-35b-a3b 0.0234 USD
   (`cost_estimate` in its card); bielik ran 4 h 20 m on CPU (0 USD). No cost
   estimate is recorded for the other hosted rows; this is not a cost ranking.

## 4. Measured — full corpus, layer 0.1 (n = 66,104)

Same metric version (0.3), different population: **not comparable with §3**
(no cross-set ranking; separate table, separate population hash).

| row | winner accuracy (95% CI) | n | note |
|---|---|---|---|
| basal-omni-1.0-ultra (local, bf16) | 0.9796 [0.977; 0.982] | 66,104 | layer 0.2 not attributed — `tracks_abstained` on every item |
| baseline:majority-class\* | 0.611 [0.607; 0.615] | 66,104 | predicts the set's modal winner ("no") |
| baseline:random\* (seed 20261027) | 0.498 [0.494; 0.502] | 66,104 | |
| baseline:constant-mean\* | — | — | yes-share MAE 0.459 · polarization MAE 0.153 (strongest trivial cohesion row) |

- **Where the 0.9796 comes from.** Margin buckets: wide 0.9986 (n = 51,855,
  78% of the corpus) · close 0.9170 (n = 13,745) · narrow 0.7310 (n = 461) ·
  tie 0.6744 (n = 43). **margin-macro 0.830 [0.791; 0.865].** The overall
  number is almost entirely the wide bucket; the contested end is 73–92%.
- **Temporal holdout** (cutoff 2026-01-01, CODEBOOK §9 rule 6): pre-cutoff
  n = 64,187 → 0.9808 [0.978; 0.983]; post-cutoff n = 1,917 → 0.9384
  [0.899; 0.966]. The model's declared training cutoff is `unknown`.
- **Layer 0.2 is not reported for this row.** answer_coverage 1.0 but
  tracks_answer_coverage 0.0 (owner decision 2026-11-04: no MAE attributed to
  a typed API that does not emit tracks).

## 5. Baselines per layer

| layer | set | baselines | status |
|---|---|---|---|
| 0.1 winner | public v0.3.1, 51 | majority-class 0.7059 · random 0.5686 | committed scorecards |
| 0.1 winner | full corpus, 66,104 | majority-class 0.611 · random 0.498 | regenerable (`sejmbench baselines --set full`), pinned by GT hash |
| 0.2 cohesion | public v0.3.1, 51 | majority-class 0.4019 / 0.1112 · random 0.4435 / 0.4294 (yes MAE / pol MAE) | committed scorecards |
| 0.2 cohesion | full corpus, 66,104 | majority-class 0.528 / 0.105 · random 0.472 / 0.463 · constant-mean 0.459 / 0.153 | `results/corpus-baselines-2026-11-03.md` |
| 3 predictive backtest | 66,044 scored divisions | carry_last 0.688 (MAE 0.287) · kNN (titles, k=5) 0.707 (0.303) · always_yes 0.388 · ewma 0.612 (0.399) · affinity 0.612 (0.419) · club_mean 0.569 (0.449) · blend 0.700 (0.359) | `results/backtest-full-corpus-2026-10-26.md` (harness v0.4.2); **no model row yet** |
| 1 vote-type awareness | — | **no baseline exists** — dictionary is v0.1.1-draft, not frozen, no scored fixtures | explicit disclosure |
| claim verification (`claimverify/0.1`) | — | no baseline exists — synthetic-template lane, no model rows | not a published layer in this release |

## 6. Model identity, parameters, limits (per row)

All rows: temperature 0, N = 1 per fixture, single attempt (transport-only
retries, content never re-rolled); no context overflow recorded.

| row | provider / runtime | weights | decoding / limits | eval date |
|---|---|---|---|---|
| qwen4-max | QwenCloud eu-central-1 MaaS (OpenAI-compatible) | unknown (provider-managed); alias pinned only by `resolved_model` echo, 52/52 | non-thinking mode, temp 0; `identity_mutable_alias: true` | 2026-12-08 |
| qwen4-35b-a3b | QwenCloud eu-central-1 MaaS | unknown; `resolved_model` echo, 52/52 | non-thinking mode (prep runs: thinking variant hit token caps with empty content), temp 0; mutable alias | 2026-12-08 |
| jev-1.14.0 | typesafe systemone hosted API | unknown; revision pinned by `resolved_model` echo, 52/52 | temp 0 server-side; binary winner output only (layer 0.2 abstained) | 2026-12-07 |
| qwen3.8-flash | QwenCloud eu-central-1 MaaS | unknown; `resolved_model` echo, 52/52 | non-thinking, temp 0; mutable alias | 2026-12-08 |
| qwen3.6-35b-a3b | QwenCloud eu-central-1 MaaS | unknown; `resolved_model` echo, 52/52 | non-thinking, temp 0; mutable alias | 2026-12-08 |
| bielik-minitron-7b-v3.0-instruct | local, llama.cpp CPU (12 threads, ctx 8192), spark-27b7 | GGUF Q4_K_M, sha256 `0c1475426645924970b9ed1383df1ce89c47b991e7b78ce9a12d3fde94455b16` | temp 0, greedy CPU decode | 2026-12-07 |
| basal-omni-1.0-ultra | local, gb10-a034 DGX Spark, basal 2.5.2 systemone | bf16, HF revision `3c1e540f61fd0e1dfa1dbf7486e037e1cf3e1a24` | temp 0, ctx 262,144 | 2026-11-06 |

`identity_mutable_alias: true` means the hosted API alias may resolve to other
weights later; the only pin is the per-record `resolved_model` echo at run
time. Re-runs may not return the same model.

## 7. Limitations (explicit, not buried)

- **Contamination.** Sejm voting records are public and may be in training
  data. All rows declare `declared_cutoff: unknown`; SejmBench never certifies
  a model as uncontaminated. The public-set cards carry no temporal-split
  block (one of the 52 fixtures is dated after the 2026-01-01 cutoff —
  far too few to split); the full-corpus row carries the frozen split
  (post n = 1,917: 0.9384 vs pre 0.9808).
- **Small n.** 51 scored items → headline CI width roughly ±10–12 pp. The
  margin buckets have n = 13 / 10 / 1, all below the pre-registered minimum
  cell count of 20 (§8.3): bucket numbers are reported, never ranked.
- **Ranking rule.** A paired difference whose 95% CI contains zero is not a
  ranking (§8.2). Several headline differences in §3 are not ranked; treat
  the ordering in the table as point estimates only.
- **Floor, not frontier.** Layers 0.1/0.2 are arithmetic on the supplied
  record. The 0.9796 corpus number says the model can count the record —
  it does not say the model "understands the Sejm".
- **No composite.** Winner accuracy and cohesion MAE are separate quantities,
  never summed into one score (§8.4).
- **Ties.** The public set has one headline tie; margin-macro weighs it as a
  full bucket (qwen4-max's 0/1 there costs it the macro top spot). On the
  full corpus the tie bucket is 0.674 (n = 43).
- **Typed API abstention is not zero error.** jev's layer 0.2 is n/a; a 0 MAE
  is never imputed.
- **Held out: v0.4 outcome contract.** The 9c Basal re-run under the v0.4
  prompt scored 0.9685 vs 9B 0.9783 on the same re-scored GT (−0.98 pp,
  McNemar χ² = 227; engine version also differs, 2.6.0 vs 2.5.2) — v0.4 is
  not fit to replace v0.3 as the default and is not in this release
  (`results/basal-9c-vs-9b-v04.md`).
- **Scope of data.** Terms 3–10 roll-call divisions (1997–2026); no other
  institution, no text/rhetoric/ideology scoring.

## 8. Measured vs proposed vs roadmap

| status | item |
|---|---|
| **measured, in this report** | layer 0.1/0.2 public set (six model rows + two baselines); layer 0.1 full corpus (one model row + baselines, with temporal split and margin buckets); content-free layer-3 baseline bars |
| **proposal / not validated — no numbers may be quoted** | layer 1 vote-type dictionary (v0.1.1-draft, coding in progress: agent coding (Mistral Vibe) pass 1 coded 200/200, code-vs-pass1 kappa 0.9409, pass 2 eligible 2026-12-27 — `docs/layer1-agreement-report.md`); layer 2 coalition time series (spec stage); layer 3 predictive backtest as a model task (protocol + baselines only, no model row); claim-verification lane `claimverify/0.1` (synthetic-template fixtures only); counterfactual input-reliance spike (perturbation pipeline + Lean spec only); v0.4 outcome lane (Basal re-run only, held out); Senat mirror (suspended) |
| **roadmap** | freeze layer-1 dictionary after both coding passes and the agreement report → leakage check; layer-2 spec; first layer-3 model row against the frozen `carry_last` / `kNN` bars; new model releases evaluated against the frozen prompt within the same metric version |

## 9. Reproduce

```
$ python3 scripts/verify_fixtures.py                 # 52 fixtures, sha256
$ python -m pytest tests/ -q
$ python3 scripts/sejmbench.py rescore-check \
    "results/qwencloud-probe-2026-12-08/SCORECARD-*.json" \
    "results/baseline-*.scorecard.json"               # every row rebuilt from raw responses
$ python3 scripts/sejmbench.py leaderboard --check    # leaderboard ↔ scorecards
```

Paired comparisons (bootstrap, seed 20261027, shared fixtures only):
`python3 scripts/sejmbench.py compare <card_a> <card_b>` — artifacts in
`results/cross-model-public-2026-12-08/`. The qwen4-max vs majority-class
comparison is committed as `COMPARE-qwen4max-vs-majority.json`.

The public leaderboard (`results/leaderboard.jsonl` + README table) carries
all eight public rows: six model rows plus the two baselines. The model
scorecards live under `results/qwencloud-probe-2026-12-08/`
(`SCORECARD-<tag>-public.json`); their per-item raw responses are committed
as card-adjacent `SCORECARD-<tag>-public.raw.tar.gz` archives (all six), and
for the three probe runs also as submission directories. `rescore-check`
reads the tars when the card's original submission paths lie outside the
repo (every file sha256-verified against the card manifest).

## 10. Artifact hashes (sha256)

| artifact | sha256 |
|---|---|
| `results/qwencloud-probe-2026-12-08/SCORECARD-qwenprobe-qwen4-max-public.json` | `341a6a9051c48a27ad682b3d53065b4fdab9a5f3837c3445b28d1360780ff60e` |
| `results/qwencloud-probe-2026-12-08/SCORECARD-qwen4-35b-public.json` | `fe32d43cd2b88f1b59ab65af0c9e3cb9d61f5b46af85e5c498732d438ca72ec6` |
| `results/qwencloud-probe-2026-12-08/SCORECARD-jev-public.json` | `da48c89edbcf8d69c5c2f53b4d8f2bf6368fe0bcddf79320a522e47f5d62524e` |
| `results/qwencloud-probe-2026-12-08/SCORECARD-qwenprobe-qwen38-flash-public.json` | `37ebd3a35cf950bf1e37a29b799c290a8d214052be43ccdace3b8a9b4ad8683b` |
| `results/qwencloud-probe-2026-12-08/SCORECARD-qwenprobe-qwen36-35b-a3b-public.json` | `81c58b6d514380b2322b35023f2b4f84c35429ad6d1aee8d42f7ac1465ed09e4` |
| `results/qwencloud-probe-2026-12-08/SCORECARD-bielik-minitron-public.json` | `05a66044fa9600e5b5a3e7f91697eb89d9eb15d4db42e7a8606a481d401baa7a` |
| `results/baseline-majority-class-public.scorecard.json` | `7faf8b7730e7255dfc0688cc5bfb3d41d39cbebcc907b657fccba615a6a69bde` |
| `results/baseline-random-public.scorecard.json` | `2a5b7a20db24eef30ff1a1b09949e7ed8924a30d768cf6b6de9b936fd261026e` |
| `results/basal-9b-full.scorecard.json` (HF-hosted, fetched by CI) | `e02eb34c832fa1f178755127dc43c15a8e4fa5b3546ddfbed6f0317cd97b65cc` |
| `results/basal-9b-full.raw.tar.gz` | `bdcc7d2e6c3e26a1ad07c9a2eb34c3ed47ce3475a13d112d2cc8f84ad4244620` |
| `results/qwencloud-probe-2026-12-08/SCORECARD-bielik-minitron-public.raw.tar.gz` | `19b4e984efa4d3cb7075ad8b987522f32a27c79d6caef7c2dd18430d4bdc3512` |
| `results/qwencloud-probe-2026-12-08/SCORECARD-jev-public.raw.tar.gz` | `43d82636edc73d040614a41ea3c029579da12b53fd01a4fe583868ad9e8229a5` |
| `results/qwencloud-probe-2026-12-08/SCORECARD-qwen4-35b-public.raw.tar.gz` | `dfa5d4c0a0ef84e767f873c237942d1d0b1c9574a88e0eba4f2e1565c67cd741` |
| `results/qwencloud-probe-2026-12-08/SCORECARD-qwenprobe-qwen36-35b-a3b-public.raw.tar.gz` | `6fd378a1bf8bb4d52a655d0d8b07f4c1b16c8facfbb6a5ef85acac5efc29ffcb` |
| `results/qwencloud-probe-2026-12-08/SCORECARD-qwenprobe-qwen38-flash-public.raw.tar.gz` | `2a9d6c6f4c9c9aa16d700f1bd23fe740996c41b5e8f66abeb27753c75bcc4a74` |
| `results/qwencloud-probe-2026-12-08/SCORECARD-qwenprobe-qwen4-max-public.raw.tar.gz` | `fb96ad6825e422af9bd719184fe511dcf27e929fc88b4411fefab4277b680a3c` |

## 11. Release-gate checklist (issue #6)

| criterion | status |
|---|---|
| repository commit, benchmark, metric, fixture-set, scorer versions identified | §2; release commit = the commit tagged `v0.5.0-pilot` |
| all published rows refer to validated scorecards with stable provenance | rescore-check green on all eight public cards; 9B verified in CI from its HF card + committed raw tar; sha256 in §10 |
| at least one baseline per published layer | §5: layers 0.1/0.2 covered; layer 3 has frozen baselines; layers with no frozen task (layer 1, claimverify) disclosed as having no suitable baseline |
| all compared rows share fixture set, task, schema, scorer | §3 rows: set hash, prompt hash, schema 1.4, harness 0.9.2 identical; §4 is a separate population, not compared |
| no ranking across metric versions or task layers | §1, §7; v0.4 lane held out |
| model identity, provider/version limits, parameters, inference date per row | §6 |
| README presents sample counts, exclusions, known limitations, contamination | README «Public pilot report» front matter (scope, measured summary, §3 sample, §7 limitations, measured/proposed/roadmap); full report: `docs/public-report.md` |
| CI green on the exact release commit | both jobs (test, lean-spec) completed + success on the tagged `v0.5.0-pilot` commit (check-runs API on the tagged SHA; run links in issue #6) |
| owner approves the public report before publication | **approved 2026-12-20** (owner, issue #6) |
| README distinguishes measured results, unvalidated proposals, roadmap | §8 |
| scope statement: understanding of decisions, official definitions, apolitical; no rhetoric/ideology scoring | §1 opening paragraph |
