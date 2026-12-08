# Probe QwenCloud — dodatkowe modele na set public (52 fixtures / 51 scored)

Data: 2026-12-08. Driver: `runner_qwen_probe.py` (ten sam harness path co arm 2:
`runner_qwen.py` main, temp 0, non-thinking, retry tylko transportowy, resume-safe).
Endpoint: `https://eu-central-1.maas.qwencloudapi.com/compatible-mode/v1/chat/completions`.
Scorer: `sejmbench.py score` (schema 1.4, seed 20261027) — identyczny kontrakt jak arm 1/2/3.
Artefakty per model: `records-qwenprobe-<tag>-public.jsonl`, `submission-qwenprobe-<tag>/`,
`SCORECARD-qwenprobe-<tag>-public.json`, `identity-qwenprobe-<tag>.json`.
Arm 2 (qwen4-35b-a3b) i CROSS-MODEL.md nietknięte.

## Layer 0.1 — winner accuracy (n=51, bootstrap cluster-sitting)

| model | accuracy | CI95 | close (n=13) | narrow (n=10) | yes MAE | pol MAE | exact track | tok in/out |
|---|---|---|---|---|---|---|---|---|
| **qwen4-max** | **0,8824** | [0,788; 0,961] | 0,923 | 0,600 | 0,0606 | 0,0851 | 0,608 | 286 918 / 13 492 |
| qwen4-35b-a3b (arm 2) | 0,8627 | [0,764; 0,944] | 0,615 | 0,800 | 0,0227 | 0,1143 | 0,510 | 286 918 / 17 090 |
| qwen3.8-flash | 0,7843 | [0,667; 0,900] | 0,538 | 0,600 | 0,1307 | 0,4495 | 0,431 | 286 970 / 16 286 |
| qwen3.6-35b-a3b | 0,7647 | [0,642; 0,880] | 0,538 | 0,600 | 0,0864 | 0,2294 | 0,255 | 286 294 / 17 577 |
| jev (arm 1) | 0,8039 | [0,686; 0,917] | 0,538 | 0,600 | n/a | n/a | — | 301 908 / 1 802 |
| bielik 7B (arm 3) | 0,7451 | [0,620; 0,863] | — | — | 0,4014 | 0,4751 | 0,255 | ~328k / ~10k |

## Porównania parowane (`sejmbench compare`, bootstrap paired, §8.2)

- qwen4-max vs qwen4-35b-a3b: mean diff +0,0196, CI95 [−0,111; +0,146] → **inside CI, not ranked**.
- qwen3.6-35b-a3b vs qwen4-35b-a3b: inside CI, not ranked (0 vs 52-item diff → patrz scorecardy).

## Wnioski

1. **qwen4-max** — najwyższy accuracy na zbiorze (0,8824) i najlepsze close (0,923 vs 0,615 arm 2),
   ale różnica vs qwen4-35b NIEistotna statystycznie (CI zawiera 0). Layer 0.2: yes MAE 0,0606
   (gorsze niż 0,0227 arm 2), polarization MAE 0,0851 (lepsze niż 0,1143). Dużo droższy model —
   do potwierdzenia cennikiem, zysk accuracy nie jest udowodniony.
2. **qwen4-35b-a3b pozostaje rekomendacją koszt/quality** dla arm 2: statystycznie remis z max,
   najlepszy yes MAE, tańszy.
3. Generacje 3.6/3.8-flash słabsze (0,76–0,78) — skok jakości siedzi w generacji 4, nie w rozmiarze.
4. Wszystkie 3 probe runy: 52/52 parsed, 0 błędów API, ~3,5 min/run — koszt łączny rzędu groszy.

Replikacja: `python3 runner_qwen_probe.py <model_id>` (kredy: QWEN_API_KEY/QWEN_BASE_URL z /opt/data/.env).
