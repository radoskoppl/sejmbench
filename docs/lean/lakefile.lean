import Lake
open Lake DSL

/-- Machine-checked seed-rule spec (CODEBOOK §1–§4). Core Lean only —
no Mathlib, no external dependencies; `lake build` after `elan` installs
the pinned toolchain. -/
package «sejmbench_lean» where

@[default_target]
lean_lib «Sejmbench» where

-- Golden-vector exporters (issues #26, #25): library targets so `lake build`
-- type-checks them alongside the spec; they are still RUN via
-- `lake env lean --run <file>.lean` (the exporter main dispatch).
@[default_target]
lean_lib «ExportVectors» where

@[default_target]
lean_lib «ExportTier2» where
