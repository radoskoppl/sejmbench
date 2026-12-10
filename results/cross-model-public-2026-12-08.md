# Cross-model eval on the public set — 2026-12-08 (calibration layers 0.1/0.2)

Status: **calibration result, not a headline benchmark.** Layers 0.1/0.2 are the
computation-on-the-given-record floor (README: "the calibration floor, not the
comprehension frontier"); the interesting target remains the layer-3 predictive
backtest. This page exists so the numbers are citable and reproducible while
layer 3 is being built.

Contract: every number below comes from one scorer (`sejmbench.py score`,
scorecard schema 1.4, harness 0.9.2) on the public set — 52 fixtures, 51 scored
(`term6-s9-v13-election` excluded by the harness as a zero-counter ineligible
for layers 0.1/0.2). Pairwise comparisons are bootstrap paired on shared
fixtures, seed 20261027; differences whose 95% CI contains 0 are **not ranked**
(CODEBOOK §8.2).

## Layer 0.1 — winner accuracy (n = 51 scored)

![Accuracy with bootstrap CI](cross-model-public-2026-12-08/fig-accuracy-ci.png)

| model / surface | accuracy | CI95 | wide (27) | close (13) | narrow (10) | tie (1) |
|---|---|---|---|---|---|---|
| qwen4-max (QwenCloud, chat) | **0.8824** | [0.788; 0.961] | 1.000 | 0.923 | 0.600 | 1.000 |
| qwen4-35b-a3b (QwenCloud, chat) — arm 2 | 0.8627 | [0.764; 0.944] | 1.000 | 0.615 | 0.800 | 1.000 |
| jev-1.14.0 (typed engine, hosted API) — arm 1 | 0.8039 | [0.686; 0.917] | 1.000 | 0.538 | 0.600 | 1.000 |
| qwen3.8-flash (QwenCloud, chat) | 0.7843 | [0.667; 0.900] | — | 0.538 | 0.600 | 1.000 |
| qwen3.6-35b-a3b (QwenCloud, chat) | 0.7647 | [0.642; 0.880] | — | 0.538 | 0.600 | 1.000 |
| bielik-minitron-7B (GGUF Q4_K_M, local CPU) — arm 3 | 0.7451 | [0.620; 0.863] | 0.889 | 0.538 | 0.600 | 1.000 |
| majority-class (committed baseline) | 0.7059 | [0.571; 0.837] | 0.815 | 0.538 | 0.600 | 1.000 |
| random (committed baseline, seeded) | 0.5686 | — | — | — | — | — |

Reading: every model clears the random baseline; only the chat models
(qwen4-max, qwen4-35b-a3b) beat majority-class by a ranked margin. qwen4-max
has the highest point estimate but is **not ranked above qwen4-35b-a3b**
(paired diff +1.96 pp, CI [−11.1; +14.6]). The typed engine (jev) does not
beat the local 7B model by a ranked margin either (+5.9 pp, CI [0.0; +13.2]) —
on this calibration layer a small local model is statistically
indistinguishable from the hosted typed API.

## Head-to-head (paired, identical fixtures)

![Paired differences](cross-model-public-2026-12-08/fig-paired-diffs.png)

| pair (A − B) | mean diff | CI95 | ranked |
|---|---|---|---|
| qwen4-35b − random | +29.4 pp | [+12.0; +46.3] | yes |
| jev − random | +23.5 pp | [+4.2; +43.1] | yes |
| qwen4-35b − majority | +15.7 pp | [+4.1; +27.8] | yes |
| qwen4-35b − bielik (local) | +11.8 pp | [+1.9; +23.5] | yes |
| jev − majority | +9.8 pp | [+2.0; +18.4] | yes |
| jev − bielik (local) | +5.9 pp | [0.0; +13.2] | no |
| jev − qwen4-35b | −5.9 pp | [−16.0; +3.8] | no |
| qwen4-max − qwen4-35b | +2.0 pp | [−11.1; +14.6] | no |

## Layer 0.2 — yes-share / polarization MAE (lower is better)

![Layer 0.2 MAE](cross-model-public-2026-12-08/fig-layer02-mae.png)

| model | yes-share MAE [CI95] | polarization MAE [CI95] | exact track set |
|---|---|---|---|
| qwen4-35b-a3b (arm 2) | **0.0227** [0.014; 0.033] | 0.1143 [0.077; 0.159] | 0.510 |
| qwen4-max | 0.0606 | 0.0851 | 0.608 |
| qwen3.6-35b-a3b | 0.0864 | 0.2294 | 0.255 |
| qwen3.8-flash | 0.1307 | 0.4495 | 0.431 |
| bielik-minitron-7B (arm 3) | 0.4014 [0.362; 0.444] | 0.4751 [0.431; 0.519] | 0.255 |
| majority-class (baseline) | 0.4019 | 0.1112 | — |
| jev-1.14.0 (arm 1) | n/a (`tracks_abstained` — typed engine, binary output only) | | |

Reading: on polarization MAE the best models are **parity with the
majority-class baseline** (qwen4-35b 0.1143 vs baseline 0.1112; paired diff
+0.003, CI [−0.035; +0.045], not ranked) — the shares layer carries no value
beyond the naive baseline; the entire ranked advantage lives in layer 0.1.
The yes-share MAE is where chat models genuinely improve on the baseline
(0.0227 vs 0.4019).

## Cost and reproducibility

Full-set inference cost is negligible: arm 2 (QwenCloud, 286 918 in / 17 090
out tokens, temp 0, non-thinking) billed at **0.0234 USD**; arm 1 (Jev,
301 908 in / 1 802 out, input-only billing) ≈ 0.019 USD at QwenCloud list
prices as anchor; arm 3 ran locally on a DGX Spark CPU (llama.cpp, 4 h 20 m,
0 USD). A full public-set pass costs cents — re-running the eval per new
model release is routine, not an event.

Artefacts: per-model scorecards, raw records and submissions in
`results/qwencloud-probe-2026-12-08/`; paired-compare JSONs and the figure
renderer in `results/cross-model-public-2026-12-08/` (`render_figures.py`
recomputes every plotted number from the committed scorecards).

## Provenance

- Scorecards: `SCORECARD-{jev,qwen4-35b,bielik-minitron}-public.json` (arms 1–3,
  run 2026-12-07/08) and `SCORECARD-qwenprobe-*` (qwen4-max, qwen3.6-35b-a3b,
  qwen3.8-flash probe, 2026-12-08) — all schema `sejmbench.scorecard/1.4`,
  0 problems each.
- Comparisons: `COMPARE-*.json` in this directory, schema `sejmbench.compare/1.0`,
  0 excluded_fixture_hash_mismatches.
- Prompt contract: CODEBOOK §5 reference block; submission hash pinned per
  scorecard; decoding temp 0, N=1, transport-only retries.
- Baselines: committed `results/baseline-{majority-class,random}-public.scorecard.json`.
