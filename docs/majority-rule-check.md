# Majority-rule check (issue #2, scope item 8)

Status: **done** — audit executed 2026-12-11 on the local official-API dump;
`seed_rule.py` and the metric schema are UNCHANGED (the seed rule stays a
documented scorer convention; the divergences below are quantified caveats,
not bugs). Tool: `scripts/majority_rule_check.py` (deterministic; semantics
pinned by `tests/test_majority_check.py`).

## Snapshot

- Source: official Sejm API voting-detail records
  (`https://api.sejm.gov.pl/sejm/term{t}/votings/{s}/{v}`), local dump
  `dump/sejm-votings/raw/` (git-ignored; regenerable from the API).
- Coverage: **432 divisions, term 3, sittings 1–28** (the local dump; the
  full-corpus roll-out is future work and changes no conclusion here — the
  divergent classes are structural, not accidental).
- Fields used: `majorityType`, `majorityVotes` (official per-division
  majority metadata), headline `yes/no/abstain/totalVoted`, per-MP `votes`
  (for the seed-rule track tally).

## Finding 1 — the official majorityType enum has five values, not three

| majorityType | n | `majorityVotes` semantics (verified on the snapshot) |
|---|---|---|
| `SIMPLE_MAJORITY` | 314 | `NO + 1` (314/314) — ex post: yes votes that would have beaten the NO count cast |
| `ABSOLUTE_MAJORITY` | 109 | `floor(totalVoted / 2) + 1` (109/109) — threshold on votes cast |
| `MAJORITY_TWO_THIRDS` | 5 | `ceil(2/3 · totalVoted)` (5/5) — TK-ruling resolutions |
| `MAJORITY_THREE_FIFTHS` | 2 | `ceil(3/5 · totalVoted)` (2/2) — veto-override class (Konstytucja art. 122(4)) |
| `STATUTORY_MAJORITY` | 2 | constant 231 = 460/2 + 1 (2/2) — votes requiring an absolute majority of the statutory number (wotum nieufności, art. 158) |

The issue body hypothesised simple / absolute / qualified; the official enum
is richer and the benchmark must not assume the class from the title — the
field is on every record and is the authoritative input.

## Finding 2 — plurality winner ≠ legally adopted motion: 4/432 (0.9%)

The seed rule (CODEBOOK §3) declares a winner by YES vs NO over club tracks;
the §14 outcome contract keys on the headline margin sign. Both are
**plurality conventions**. On `majorityType` != SIMPLE the law additionally
requires the YES count to reach the official threshold; a plurality YES below
it is NOT adoption. Divergent divisions (plurality YES, legally not adopted):

| id | type | majorityVotes | headline yes:no | seed yes:no |
|---|---|---|---|---|
| term3-s7-v1 | THREE_FIFTHS | 267 | 258:186 | 254:186 |
| term3-s7-v2 | THREE_FIFTHS | 267 | 260:172 | 256:172 |
| term3-s24-v3 | ABSOLUTE | 222 | 201:163 | 197:163 |
| term3-s24-v57 | ABSOLUTE | 222 | 221:219 | 221:216 |

The reverse direction (seed NO-winner on an adopted motion) and seed/headline
ties produce no additional divergences beyond the one below.

## Finding 3 — seed vs headline asymmetry through `inni`: 1/432

`term3-s14-v10`: tracks 198:201 (seed winner NO), headline 201:201 (tie after
3 unaffiliated YES) — legally a tie, i.e. no adoption. The seed `tie` flag is
computed over tracks only and is FALSE here while the headline (and the legal
result) is a tie. This is the known tracks-vs-headline boundary (CODEBOOK §13
already keys the reported `tie` bucket on `margin_all` for exactly this
reason); recorded here as a measured instance, no change.

## Finding 4 — seed ties: 4/432

All four are covered by the §3 convention (earlier seed wins; `seed_rule.tie`
exposed; a tie is never "the motion passed"). Under the legal reading a tied
simple-majority vote is no adoption — consistent with the convention's
"never passed" rule once the tie flag is consulted.

## Conclusions (recorded; no code change)

1. The seed-rule winner and the §14 headline outcome are plurality
   conventions of this benchmark. For ~0.9% of divisions (all non-SIMPLE
   majority types) the legally correct statement is "the motion was NOT
   adopted" although both conventions say YES — any prose that reads the
   benchmark "winner" as the legal passage must carry this caveat.
2. `majorityType`/`majorityVotes` are the authoritative majority metadata;
   incorporating them into the metric (e.g. a `legal_pass` field or
   outcome=NO/TIE semantics on threshold failure) is a metric-version event
   (CODEBOOK §3/§14 version discipline) and is deliberately NOT done here.
3. Tie semantics: unchanged; the §3 scorer-convention wording (tie never
   reported as passed) stands, now with a measured instance of the tracks vs
   headline tie asymmetry.
