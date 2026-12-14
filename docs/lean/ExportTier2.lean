import Lean
import Sejmbench.MetricExt

/-!
# Tier-2 golden-vector exporter (issue #25)

Computes the `expected` block of every vector in
`test-vectors/tier2.json` DIRECTLY from the machine-checked definitions in
`Sejmbench.MetricExt` (marginAll / inniYes..inniNoVote / inniClubs /
overallPolarization / scoredTracks / trackYesShare / trackPolarization) and
prints one line per vector:

    <vector_id>\t<compact JSON of the expected block>

The input records are READ from tier2.json (never transcribed), so the
expected values cannot drift from the definitions. Values are exact rational
pairs (`{"num":..,"den":..}` — unreduced; the reference implementation
reports floats rounded to 4 decimals, rounding is a reporting concern).
`inni_clubs` and `tracks` are reported in SORTED club order (seed_rule.py
reports `sorted(inni.keys())` and `sorted(tracks.items())`; `List.mergeSort`
is runtime-evaluated and deterministic).

The JSON helpers (parseKind/recordsOfInput/jstr/joinComma) duplicate the
Tier-1 exporter's (`ExportVectors.lean`) rather than importing it: both
files declare a top-level `main` for the `--run` dispatch, and Lean 4.36
rejects re-declaring an imported name. The duplication is small and stable;
the Tier-1 exporter is deliberately untouched.

Why Lean does not emit the final file: Lean core has no sha256, and the
committed manifest carries provenance fields (lean_commit,
seed_rule_sha256, metric_ext_sha256, codebook_sha256) plus canonical
pretty-printing in the file's original key order. Those live in
`scripts/tier2_export.py`, the canonicalizer: it runs this exporter, replaces
every vector's `expected` block with the Lean-computed values, recomputes
per-vector integrity sha256, pins the provenance hashes, and byte-compares
the regenerated file with the committed one (`--check`, exit 1 on drift —
the CI step). Same division of labour as the Tier-1 exporter (#26).
-/

open Lean Sejmbench

/-- Map an API-style kind string to the formal `VoteKind`; unknown kinds
are a loud error, never silently ignored. (Duplicate of the Tier-1
exporter's `parseKind` — see the module docstring.) -/
def parseKind2 (s : String) : Except String VoteKind :=
  match s with
  | "yes" => Except.ok .yes
  | "no" => Except.ok .no
  | "abstain" => Except.ok .abstain
  | "absent" => Except.ok .absent
  | "noVote" => Except.ok .noVote
  | other => Except.error ("unknown vote kind: " ++ other)

/-- Rebuild the division from a vector's `input` array. `mp` is present in
the JSON but plays no role in the spec, so it is not read. -/
def recordsOfInput2 (arr : Array Json) : Except String Division :=
  arr.foldl (fun acc r =>
    match acc with
    | Except.error e => Except.error e
    | Except.ok d =>
      match Json.getStr? (Json.getObjValD r "club"),
            Json.getStr? (Json.getObjValD r "kind") with
      | Except.ok club, Except.ok kindS =>
        match parseKind2 kindS with
        | Except.ok kind => Except.ok (d ++ [Record.mk club kind])
        | Except.error e => Except.error e
      | Except.error e, _ => Except.error e
      | _, Except.error e => Except.error e)
    (Except.ok [])

/-- Minimal JSON string escaping (quotes and backslashes; the vector data
is ASCII club labels, but the renderer stays correct for any string). -/
def escChars2 : List Char → String
  | [] => ""
  | c :: cs =>
    (if c == '"' then "\\\"" else if c == '\\' then "\\\\" else String.singleton c)
    ++ escChars2 cs

def jstr2 (s : String) : String := "\"" ++ escChars2 s.toList ++ "\""

def joinComma2 : List String → String
  | [] => ""
  | [x] => x
  | x :: xs => x ++ "," ++ joinComma2 xs

/-- Sort clubs by codepoint order (the order seed_rule.py reports for
`tracks` and `inni_clubs`). -/
def sortedClubs (cs : List String) : List String :=
  List.mergeSort cs (fun a b => decide (a < b))

def fracJson (f : Frac) : String :=
  "{\"num\":" ++ toString f.num ++ ",\"den\":" ++ toString f.den ++ "}"

def trackRowJson (d : Division) (c : String) : String :=
  let n := trackActive d c
  "{" ++ "\"club\":" ++ jstr2 c
    ++ ",\"n\":" ++ toString n
    ++ ",\"yes\":" ++ toString (clubYes d c)
    ++ ",\"no\":" ++ toString (clubNo d c)
    ++ ",\"abstain\":" ++ toString (clubAbstain d c)
    ++ ",\"yes_share\":" ++ fracJson (trackYesShare d c)
    ++ ",\"polarization\":" ++ fracJson (trackPolarization d c)
    ++ "}"

/-- Canonical compact JSON of the Tier-2 expected block, computed from the
machine-checked MetricExt definitions. Field order matches the committed
tier2.json `expected` blocks. -/
def expectedJson2 (d : Division) : String :=
  let it := "{\"YES\":" ++ toString (inniYes d)
    ++ ",\"NO\":" ++ toString (inniNo d)
    ++ ",\"ABSTAIN\":" ++ toString (inniAbstain d)
    ++ ",\"ABSENT\":" ++ toString (inniAbsent d)
    ++ ",\"NO_VOTE\":" ++ toString (inniNoVote d)
    ++ "}"
  let ic := "[" ++ joinComma2 ((sortedClubs (inniClubs d)).map (fun c => jstr2 c)) ++ "]"
  let tr := "[" ++ joinComma2 ((sortedClubs (scoredTracks d)).map (fun c => trackRowJson d c)) ++ "]"
  "{" ++ "\"margin_all\":" ++ toString (marginAll d)
    ++ ",\"inni_totals\":" ++ it
    ++ ",\"inni_clubs\":" ++ ic
    ++ ",\"overall_polarization\":" ++ fracJson (overallPolarization d)
    ++ ",\"tracks\":" ++ tr
    ++ "}"

/-- One output line per vector: `<vector_id>\t<expected JSON>`. -/
def vectorLine2 (v : Json) : Except String String := do
  let vid ← Json.getStr? (Json.getObjValD v "vector_id")
  let inp ← Json.getArr? (Json.getObjValD v "input")
  let d ← recordsOfInput2 inp
  Except.ok (vid ++ "\t" ++ expectedJson2 d)

def main (args : List String) : IO UInt32 := do
  let path := match args with
    | [] => "test-vectors/tier2.json"
    | p :: _ => p
  let content ← IO.FS.readFile path
  match Json.parse content with
  | Except.ok j =>
    match Json.getArr? (Json.getObjValD j "vectors") with
    | Except.ok vs =>
      vs.toList.forM (fun v =>
        match vectorLine2 v with
        | Except.ok line => IO.println line
        | Except.error e => throw (IO.userError e))
      return 0
    | Except.error e => throw (IO.userError ("vectors: " ++ e))
  | Except.error e => throw (IO.userError ("parse: " ++ e))
