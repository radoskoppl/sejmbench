# Layer 1 validation sample — hand-coding instrument (#2)

Purpose: a second reading of the official `description` strings by an agent
coder (Mistral Vibe), independent of the classifier
(`layer1_dictionary.json`), to measure whether the deterministic rules agree
with how a Polish reader parses the formula.
Agreement numbers go into `docs/layer1-agreement-report.md` and gate the
CODEBOOK section 10 freeze.

Status: **pass 1 coded 200/200; pass 2 pending**. Coding is performed by the
agent (Mistral Vibe), not the maintainer: this is agent-vs-rules agreement —
a self-audit of the deterministic rules by an AI coder, NOT independent
human validation. Pass 1 closed 2026-12-20 (UTC); pass 2 becomes eligible
from 2026-12-27 (>= 7 days). Both passes using the same model family is a
correlation risk recorded in the report.

## Sheets

- `docs/layer1-coding/pass1.csv` — 200 tuning formulas (row_id, description,
  empty `bucket` and `notes` columns), generated with seed 20261027.
- `docs/layer1-coding/pass2.csv` — the same 200 rows in a different seeded
  order (seed 20261028); a fresh copy for the second pass.

Both sheets are generated from `docs/layer1-validation-sample.csv` by
`scripts/layer1_coding_sheets.py` and CI-checked (`--check`). Do not edit
`row_id` or `description`; do not reorder rows. Only fill `bucket` (and
optionally `notes`).

`row_id` is a stable hash of the description text — it joins the passes and
the deterministic classifier output without exposing the classifier's label.
`divisions` (how many divisions carry the formula) is deliberately not shown:
the bucket must be judged from the description text alone.

## Protocol

Coding is done by a fresh agent session (Mistral Vibe, headless `vibe -p`):
the coder receives only `row_id` + `description` from the sheet and the
closed bucket set below (no classifier output, no dictionary, no
`divisions`), and returns a `row_id,bucket` mapping that is written into the
sheet. Pass 1 ran 2026-12-20 (200/200 rows, 4 batches of 50); pass 2 must be
a fresh session that never sees pass 1.

1. Fill `bucket` for every row of **pass1.csv** in one sitting (or as one
   coherent pass) using only the description text.
2. Wait at least **7 days** before **pass2.csv**. Do not look at pass1 while
   coding pass2.
3. Use the closed bucket set below (exactly one label per row).
4. After both passes: run the agreement script and copy its markdown block
   into `docs/layer1-agreement-report.md`; adjudicate the pass1/pass2
   disagreements there.

Validation that a pass file is well-formed (unknown label = error, blank =
not coded yet):

```bash
python scripts/layer1_agreement.py            # metrics JSON (stdout)
python scripts/layer1_agreement.py --write    # update docs/layer1-agreement-metrics.json
python scripts/layer1_agreement.py --strict   # exit 1 until every row is coded in both passes
python scripts/layer1_agreement.py --markdown # paste-ready report block
```

## Allowed buckets (closed set)

The label is the dominant procedural ACT of the vote (axis decision recorded
in CODEBOOK section 10), not the subject of the voted item.

| bucket | meaning |
|---|---|
| `bill_whole` | whole bill — e.g. `całość projektu ustawy` (third reading vote on the whole bill) |
| `resolution_whole` | whole resolution — e.g. `całość projektu uchwały / rezolucji` |
| `first_reading_rejection` | motion to reject a bill at first reading (`w pierwszym czytaniu` / `w I czytaniu`) |
| `rejection` | any other motion to reject (`odrzucenie` of a bill, report, Senate amendment, information, ...) |
| `committee_composition` | change in the personal composition of committees (`zmiany w składach osobowych komisji`) |
| `election` | election / choice of a person or body (`wybór`, `nad wyborem`; NOT electoral-law bills containing `wyborcz-`) |
| `wotum` | vote of confidence / no-confidence (`wotum`) |
| `re_enactment` | re-enactment of a bill (`ponowne uchwalenie`) |
| `appointment` | appointment (`powołanie`) |
| `dismissal` | dismissal (`odwołanie`) |
| `unspecified` | the description fits no bucket, or the formula is genuinely ambiguous (reported separately; excluded from layer-1 scoring) |

Tension case to watch (CODEBOOK section 10): `wniosek w sprawie wyboru
nowego składu osobowego Komisji...` concerns both committee composition and
election — under the act-axis it is `election`. If you think the natural
reading differs, code what you honestly believe the dominance is and note the
tension in `notes`; the adjudication in the report decides whether the axis
decision survives the freeze.
