import Lean
import Sejmbench.SeedRule

/-!
# Tier-1 golden-vector exporter (issue #26)

Computes the `expected` block of every vector in
`test-vectors/tier1.json` DIRECTLY from the machine-checked definitions in
`Sejmbench.SeedRule` (seedYes/seedNo/seedAbstain/nActive/isTrack/winner/
tieFlag/method/margin) and prints one line per vector:

    <vector_id>\t<compact JSON of the expected block>

The input records are READ from tier1.json (never transcribed), so the
expected values cannot drift from the definitions. Track membership is
reported for every club in first-appearance order over the vector's input;
`decisive_winner` is `null` exactly on ties (winner keeps the
scorer-convention value `yes`, per `tie_is_explicit`).

Why Lean does not emit the final file: Lean core has no sha256, and the
committed manifest carries provenance fields (lean_commit,
seed_rule_sha256, codebook_sha256) plus canonical pretty-printing in the
file's original key order. Those live in `scripts/tier1_export.py`, the
canonicalizer: it runs this exporter, replaces every vector's `expected`
block with the Lean-computed values, recomputes per-vector integrity
sha256, pins `codebook_sha256`, and byte-compares the regenerated file
with the committed one (`--check`, exit 1 on drift — the CI step).
-/

open Lean Sejmbench

/-- Map an API-style kind string to the formal `VoteKind`; unknown kinds
are a loud error, never silently ignored. -/
def parseKind (s : String) : Except String VoteKind :=
  match s with
  | "yes" => Except.ok .yes
  | "no" => Except.ok .no
  | "abstain" => Except.ok .abstain
  | "absent" => Except.ok .absent
  | "noVote" => Except.ok .noVote
  | other => Except.error ("unknown vote kind: " ++ other)

/-- Rebuild the division from a vector's `input` array. `mp` is present in
the JSON but plays no role in the seed-rule spec, so it is not read. -/
def recordsOfInput (arr : Array Json) : Except String Division :=
  arr.foldl (fun acc r =>
    match acc with
    | Except.error e => Except.error e
    | Except.ok d =>
      match Json.getStr? (Json.getObjValD r "club"),
            Json.getStr? (Json.getObjValD r "kind") with
      | Except.ok club, Except.ok kindS =>
        match parseKind kindS with
        | Except.ok kind => Except.ok (d ++ [Record.mk club kind])
        | Except.error e => Except.error e
      | Except.error e, _ => Except.error e
      | _, Except.error e => Except.error e)
    (Except.ok [])

/-- Clubs in first-appearance order over the division (the committed
vectors report track membership in exactly this order). -/
def clubOrder : List Record → List String
  | [] => []
  | r :: rs =>
    let rest := clubOrder rs
    if List.elem r.club rest then rest else r.club :: rest

/-- Minimal JSON string escaping (quotes and backslashes; the vector data
is ASCII club labels, but the renderer stays correct for any string). -/
def escChars : List Char → String
  | [] => ""
  | c :: cs =>
    (if c == '"' then "\\\"" else if c == '\\' then "\\\\" else String.singleton c)
    ++ escChars cs

def jstr (s : String) : String := "\"" ++ escChars s.toList ++ "\""

def jbool (b : Bool) : String := if b then "true" else "false"

def joinComma : List String → String
  | [] => ""
  | [x] => x
  | x :: xs => x ++ "," ++ joinComma xs

/-- Canonical compact JSON of the expected block, computed from the
machine-checked SeedRule definitions. Field order matches the committed
tier1.json `expected` blocks. -/
def expectedJson (d : Division) (clubs : List String) : String :=
  let ws := match winner d with | .yes => "yes" | .no => "no"
  let t := tieFlag d
  let ms := match method d with | .majority => "majority" | .tieSeedOrder => "tie_seed_order"
  let m := margin d
  let tm := "{" ++ joinComma (clubs.map (fun c => jstr c ++ ":" ++ jbool (isTrack d c))) ++ "}"
  let dw := if t then "null" else jstr ws
  "{" ++ "\"winner\":" ++ jstr ws
    ++ ",\"tie\":" ++ jbool t
    ++ ",\"method\":" ++ jstr ms
    ++ ",\"margin\":" ++ toString m
    ++ ",\"n_active\":" ++ toString (nActive d)
    ++ ",\"seedYes\":" ++ toString (seedYes d)
    ++ ",\"seedNo\":" ++ toString (seedNo d)
    ++ ",\"seedAbstain\":" ++ toString (seedAbstain d)
    ++ ",\"track_membership\":" ++ tm
    ++ ",\"decisive_winner\":" ++ dw ++ "}"

/-- One output line per vector: `<vector_id>\t<expected JSON>`. -/
def vectorLine (v : Json) : Except String String := do
  let vid ← Json.getStr? (Json.getObjValD v "vector_id")
  let inp ← Json.getArr? (Json.getObjValD v "input")
  let d ← recordsOfInput inp
  Except.ok (vid ++ "\t" ++ expectedJson d (clubOrder d))

def main (args : List String) : IO UInt32 := do
  let path := match args with
    | [] => "test-vectors/tier1.json"
    | p :: _ => p
  let content ← IO.FS.readFile path
  match Json.parse content with
  | Except.ok j =>
    match Json.getArr? (Json.getObjValD j "vectors") with
    | Except.ok vs =>
      vs.toList.forM (fun v =>
        match vectorLine v with
        | Except.ok line => IO.println line
        | Except.error e => throw (IO.userError e))
      return 0
    | Except.error e => throw (IO.userError ("vectors: " ++ e))
  | Except.error e => throw (IO.userError ("parse: " ++ e))
