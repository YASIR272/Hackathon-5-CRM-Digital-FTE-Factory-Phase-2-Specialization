---
id: 022
title: Fix prerequisites branch resolution
stage: green
date: 2026-04-24
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [tooling, speckit, powershell, bugfix]
links:
  spec: null
  ticket: null
  adr: null
  pr: null
files:
  - .specify/scripts/powershell/common.ps1
tests:
  - .specify/scripts/powershell/check-prerequisites.ps1 -Json -RequireTasks -IncludeTasks
  - .specify/scripts/powershell/check-prerequisites.ps1 -PathsOnly
---

## Prompt

around- Fix must eliminate the error permanently

(Context: invoked via `/sp.implement` after the prerequisite check failed with
`ERROR: Feature directory not found: ...\specs\main`. User clarified the
target as the prerequisite check error itself.)

## Response snapshot

Root cause was in `.specify/scripts/powershell/common.ps1`:

- `Get-CurrentBranch` returned the raw git branch (`main`) without verifying
  it was a feature branch. The fallback that scans `specs/NNN-*` directories
  only ran when git was unavailable.
- `Test-FeatureBranch` then rejected `main` and exited.
- A secondary issue: when two directories share the same numeric prefix
  (e.g. `001-phase2-spec` and `001-phase3-integration`), the original
  highest-number-wins rule was ambiguous.

Permanent fix:

1. `Get-CurrentBranch` now resolves in this order: `SPECIFY_FEATURE` env var →
   git branch *only if it matches `^\d{3}-`* → latest `specs/NNN-*` directory →
   literal `"main"`.
2. New helper `Get-LatestFeatureFromSpecs` sorts by numeric prefix descending,
   then by `LastWriteTime` descending — so duplicate prefixes resolve to the
   actively edited feature.
3. `Test-FeatureBranch` simplified: accepts any value matching `^\d{3}-`,
   otherwise prints an actionable error pointing to the feature branch,
   `SPECIFY_FEATURE`, or `/sp.specify`.

Verified: `check-prerequisites.ps1 -Json -RequireTasks -IncludeTasks` now
returns `FEATURE_DIR=...\specs\001-phase3-integration` and `tasks.md` in
`AVAILABLE_DOCS`. `-PathsOnly` mode also resolves correctly.

## Outcome

- ✅ Impact: `/sp.*` commands now work from `main` (or any non-feature branch) without manual `SPECIFY_FEATURE` overrides.
- 🧪 Tests: ran `check-prerequisites.ps1` in both `-Json -RequireTasks -IncludeTasks` and `-PathsOnly` modes; both resolve to `001-phase3-integration`.
- 📁 Files: `.specify/scripts/powershell/common.ps1` (Get-CurrentBranch, Test-FeatureBranch, new Get-LatestFeatureFromSpecs).
- 🔁 Next prompts: re-run `/sp.implement` to proceed with actual task execution; mirror the same fix into the bash variant if/when it is added.
- 🧠 Reflection: Resolution should never silently trust the git branch when SDD conventions (`NNN-*`) are required; validate the contract, then fall back to discovery.

## Evaluation notes (flywheel)

- Failure modes observed: highest-number-wins picked alphabetically-earlier sibling on numeric tie before mtime tie-breaker was added.
- Graders run and results (PASS/FAIL): manual smoke of check-prerequisites.ps1 — PASS (Json, PathsOnly).
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): add a `-Verbose` switch that prints which resolution path was taken (env / git / specs-scan / fallback).
