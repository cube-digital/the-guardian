# Rust Conformance Suite Plan

**Goal:** Give The Guardian a self-contained way to prove its Rust gates actually fire, plus the reusable Rust CI workflow those gates live in.
**Spec:** this plan is self-contained.
**Architecture:** A `conformance/` tree in this repo holds tiny standalone Rust crates, each carrying one deliberate defect and a `case.toml` declaring which gate must catch it and what outcome is expected. A Python runner discovers cases by glob and asserts actual-vs-expected. A new `rust-ci.yml` reusable workflow provides the gates; `self-check.yml` runs the conformance suite on every PR to this repo, so the platform gets a regression suite it has never had.

## Why in-repo and not a separate fixture repo

The Guardian is currently unprovable precisely because its test subjects live in other repositories. A separate fixture repo rebuilds that dependency with cross-repo triggering as the new rot vector. In-repo, `self-check.yml` can call `uses: ./.github/workflows/rust-ci.yml` and assert against the fixture in the same PR that changes the workflow.

## Global Constraints

- **Do not repeat the `lint-command` mistake.** In `python-django-ci.yml`, `lint-command` is `required: true`, so docupal escapes it with `lint-command: echo "lint check temporarily skipped"`. Every command input in `rust-ci.yml` is optional, has a working default, and is skipped when passed an empty string.
- Third-party actions (anything not `actions/*` or `github/codeql-action/*`) are pinned to a full commit SHA with the tracked tag in a trailing comment, per the Action Pinning Policy in README.md. Resolve SHAs at execution time with `gh api repos/<owner>/<repo>/commits/<tag> --jq '.sha'` and confirm 40 hex characters. Never fabricate a SHA.
- Every workflow gets a `concurrency:` block matching the house shape: `group: guardian-<name>-${{ github.workflow }}-${{ github.ref }}`, `cancel-in-progress: true`.
- Conformance case crates are **not** workspace members and there is no root `Cargo.toml`. `cargo` commands at the repo root must stay a no-op.
- The runner SKIPs (never fails) a check whose tool is not installed, mirroring how `scripts/validate.sh` already skips actionlint/yamllint locally.
- After editing any YAML or JSON, run `bash scripts/validate.sh`.

## Review Focus

- Does `conformance/run.py` actually fail the suite when a gate stops firing? Break one case deliberately (fix the defect) and confirm the runner reports a failure rather than passing.
- Does the `clean` negative control pass *every* gate? A fixture that only proves gates fire, without proving they stay quiet on good code, tunes the platform toward noise.
- Is `vuln-dependency` free of a committed `Cargo.lock`? A committed lock with chrono 0.4.19 raises permanent Dependabot alerts on this public repo.
- Are all `rust-ci.yml` inputs optional with working defaults (the `lint-command` lesson)?

## Tasks

### T1: Conformance runner and case schema

Create `conformance/README.md` explaining that this tree is deliberately broken, that each case directory is a standalone crate excluded from any workspace, and documenting the `case.toml` schema below.

Create `conformance/run.py` (executable, `python3`, stdlib only — `tomllib` is stdlib on 3.11+).

Behaviour:
- Discovers cases by globbing `conformance/rust/cases/*/case.toml` relative to the repo root (derive the root from `__file__`, do not depend on the caller's cwd).
- `--list` prints case ids and exits 0. `--case <id>` runs one case. No args runs all.
- For each `[[check]]` in a case: run `cmd` with `shell=True`, `cwd` set to the case directory, capturing combined stdout+stderr.
- Resolve the check's outcome:
  - If the first token of `cmd` (or, for `cargo <sub>`, the `cargo-<sub>` binary) is not on PATH → **SKIP**.
  - `expect = "fail"` passes when the exit code is non-zero; `expect = "pass"` passes when it is zero.
  - If `expect_output` is set, it is a regex that must also match the combined output (`re.search`, not anchored).
- Prints one line per check: `PASS` / `FAIL` / `SKIP`, the case id, the gate, and on failure the expected-vs-actual plus the last 20 lines of output.
- Prints a summary count and exits 1 if any check FAILed, 0 otherwise. SKIPs never fail the run but are counted and listed in the summary.

`case.toml` schema (document this exactly in the README):

```toml
id = "clippy-lint"
description = "unwrap() on a Result in library code must be rejected by clippy"
gate = "clippy"
tier = "A"            # A = exit-code assertable; B = SARIF-based, not yet implemented

[[check]]
cmd = "cargo clippy --quiet --all-targets -- -D warnings"
expect = "fail"       # "pass" | "fail"
expect_output = "unwrap"   # optional regex over combined stdout+stderr
```

Add `conformance/rust/cases/*/Cargo.lock` and `conformance/rust/cases/*/target/` to `.gitignore`.

### T2: Clean negative-control case

`conformance/rust/cases/clean/` — a tiny, idiomatic, correctly formatted crate that must pass every Tier-A gate. This is the false-positive guard; without it the suite only proves gates are loud, not that they are right.

- `Cargo.toml`: name `conformance-clean`, `edition = "2021"`, `license = "MIT"`, one well-maintained dependency with a permissive license (use `serde = "1"`), and `[workspace]` left empty (`[workspace]` with no members) so cargo treats it as its own workspace root rather than searching upward.
- `src/lib.rs`: a small function with real logic (e.g. a checked parse returning `Result`), no `unwrap()`, plus a passing `#[cfg(test)]` test.
- `deny.toml`: allow-list `MIT`, `Apache-2.0`, `BSD-3-Clause`, `ISC`, `Unicode-3.0`; `[advisories]` and `[sources]` left at defaults.
- `case.toml` with `tier = "A"` and four checks, all `expect = "pass"`: `cargo fmt --check`, `cargo clippy --quiet --all-targets -- -D warnings`, `cargo test --quiet`, `cargo deny check`.

Run `cargo fmt` on it before committing so the formatting check genuinely passes.

### T3: Code-defect cases

Three standalone crates, same shape as `clean` (own `Cargo.toml` with empty `[workspace]`, `src/lib.rs`, `case.toml`), each with exactly one planted defect and one check expecting `fail`:

1. `conformance/rust/cases/fmt-violation/` — source with wrong indentation, missing spaces around operators, and a line well over 100 characters. Check: `cargo fmt --check`, `expect = "fail"`. Do **not** run `cargo fmt` on this case.
2. `conformance/rust/cases/clippy-lint/` — a function calling `.unwrap()` on a `Result` plus a needless `.clone()` on a `Copy` type. Check: `cargo clippy --quiet --all-targets -- -D warnings`, `expect = "fail"`, `expect_output = "unwrap|clone"`. Keep the file correctly formatted so this case isolates clippy from rustfmt.
3. `conformance/rust/cases/failing-test/` — a `#[test]` with an assertion that is deliberately false, and a comment saying so. Check: `cargo test --quiet`, `expect = "fail"`. Keep it formatted and clippy-clean so it isolates the test gate.

Each `case.toml` gets `tier = "A"` and a `description` naming the gate it targets.

### T4: Dependency-policy cases

Two cases exercising `cargo-deny`. These need `cargo-deny` installed; the runner SKIPs them when it is absent.

1. `conformance/rust/cases/vuln-dependency/`
   - `Cargo.toml` pinning `chrono = "=0.4.19"` (verified: carries RUSTSEC-2020-0159, and pulls `time 0.1.44` which carries RUSTSEC-2020-0071).
   - **Do not commit `Cargo.lock`** — a committed lock with this pin raises permanent Dependabot alerts on this public repo. The check generates one at run time.
   - `deny.toml`: `[advisories]` with `yanked = "deny"`; licenses permissive enough that only the advisory fires.
   - `case.toml` check: `cmd = "cargo generate-lockfile --offline || cargo generate-lockfile; cargo deny check advisories"`, `expect = "fail"`, `expect_output = "RUSTSEC-2020-0159|RUSTSEC-2020-0071|advisor"`. Use a permissive regex here — advisory IDs for a crate can be superseded upstream, and the case should survive that.
   - `src/lib.rs`: minimal, must actually reference `chrono` so the dependency is real.

2. `conformance/rust/cases/forbidden-license/`
   - Tests the license policy **without a network dependency or a real copyleft crate**: add a local path dependency `vendor/copyleft-dep/` whose `Cargo.toml` declares `license = "AGPL-3.0"`.
   - Root `deny.toml` allow-lists only `MIT`, `Apache-2.0`, `ISC` — so the AGPL path dependency must be rejected.
   - `case.toml` check: `cargo deny check licenses`, `expect = "fail"`, `expect_output = "AGPL|license"`.

Both get `tier = "A"`.

### T5: Reusable Rust CI workflow

Create `.github/workflows/rust-ci.yml`, matching the house style of the existing reusable workflows (timeouts, `persist-credentials: false`, least-privilege `permissions`, the concurrency shape from Global Constraints).

Inputs — **all optional**, empty string skips the step:

| input | default |
|---|---|
| `rust-version` | `"stable"` |
| `working-directory` | `"."` |
| `fmt-command` | `cargo fmt --all --check` |
| `clippy-command` | `cargo clippy --all-targets --all-features -- -D warnings` |
| `test-command` | `cargo test --locked --all-features` |
| `deny-args` | `check` |

`working-directory` is required for the conformance suite to call this workflow against a subdirectory, and makes the workflow usable from monorepos. Apply it via `defaults.run.working-directory`.

Two jobs:
- `quality` — checkout, install the toolchain with `dtolnay/rust-toolchain` (components `rustfmt, clippy`), cache with `Swatinem/rust-cache`, then run fmt / clippy / test, each guarded by `if: inputs.<x>-command != ''`.
- `deny` — checkout plus `EmbarkStudios/cargo-deny-action`, guarded by `if: inputs.deny-args != ''`.

All three of those actions are third-party and must be SHA-pinned per Global Constraints.

Add a comment above `deny-args` noting that teams worried about a newly published advisory breaking CI overnight can pass `check licenses bans sources` and run advisories on a schedule instead — the same advisory-first posture this repo already uses for Codex review and Scorecard.

**Ruling (fix round 1):** this input was originally specified as `deny-command` defaulting to `cargo deny check`. Review found the workflow had to strip the `cargo deny ` prefix by string surgery before handing the rest to the action, which accepts only subcommand arguments. An input named `*-command` that accepts exactly one prefix is a workaround generator — the precise thing this task exists to avoid — so it was renamed to `deny-args` and passed through verbatim. Free to do now; a breaking major-version change once any repo pins `@v1`.

### T6: Wire conformance into the platform's own CI

1. `.github/workflows/self-check.yml` — add a `conformance` job: checkout, `dtolnay/rust-toolchain` (stable, with `rustfmt, clippy`, SHA-pinned), install cargo-deny via `taiki-e/install-action` **or** `cargo install cargo-deny --locked` (prefer the former for speed; SHA-pin it), then `python3 conformance/run.py`. Give it `timeout-minutes: 20`.
2. Create `renovate.json` at the repo root — this repo currently has no Renovate config of its own, only the exportable preset. It should extend its own preset and ignore the fixture tree, whose pins are deliberate:

```json
{
  "$schema": "https://docs.renovatebot.com/renovate-schema.json",
  "extends": ["github>cube-digital/the-guardian//policies/renovate-base.json"],
  "ignorePaths": ["conformance/**"]
}
```

Do **not** add the ignore to `policies/renovate-base.json` — that preset is consumed by other repos and the conformance tree is specific to this one.

```relay-plan
{
  "slug": "rust-conformance",
  "suite": "bash scripts/validate.sh && python3 conformance/run.py --allow-empty && python3 conformance/test_run.py",
  "setup": "cargo install cargo-deny --locked || true",
  "tasks": [
    {
      "id": "T1", "title": "Conformance runner and case schema", "tier": "mid", "code": "prose", "risk": "low",
      "files": ["conformance/README.md", "conformance/run.py", "conformance/test_run.py", ".gitignore"], "deps": [],
      "behaviors": ["discovers cases by glob and reports pass/fail/skip per check", "exits non-zero when any check's actual outcome differs from expected", "skips a check only when a tool's absence is unambiguously proven", "never exits 0 without having run a case's command"],
      "tests": 8,
      "done": "python3 conformance/run.py --list && python3 conformance/run.py --allow-empty && python3 conformance/test_run.py"
    },
    {
      "id": "T2", "title": "Clean negative-control case", "tier": "cheap", "code": "complete", "risk": "low",
      "files": ["conformance/rust/cases/clean/Cargo.toml", "conformance/rust/cases/clean/deny.toml", "conformance/rust/cases/clean/src/lib.rs", "conformance/rust/cases/clean/case.toml"], "deps": ["T1"],
      "behaviors": ["a clean crate passes every Tier-A gate"],
      "tests": 0,
      "done": "python3 conformance/run.py --case clean"
    },
    {
      "id": "T3", "title": "Code-defect cases (fmt, clippy, test)", "tier": "cheap", "code": "complete", "risk": "low",
      "files": ["conformance/rust/cases/fmt-violation/Cargo.toml", "conformance/rust/cases/fmt-violation/src/lib.rs", "conformance/rust/cases/fmt-violation/case.toml", "conformance/rust/cases/clippy-lint/Cargo.toml", "conformance/rust/cases/clippy-lint/src/lib.rs", "conformance/rust/cases/clippy-lint/case.toml", "conformance/rust/cases/failing-test/Cargo.toml", "conformance/rust/cases/failing-test/src/lib.rs", "conformance/rust/cases/failing-test/case.toml"], "deps": ["T1"],
      "behaviors": ["rustfmt rejects misformatted source", "clippy rejects unwrap and needless clone under -D warnings", "cargo test fails on a false assertion"],
      "tests": 0,
      "done": "python3 conformance/run.py --case fmt-violation && python3 conformance/run.py --case clippy-lint && python3 conformance/run.py --case failing-test"
    },
    {
      "id": "T4", "title": "Dependency-policy cases (advisory, license)", "tier": "mid", "code": "prose", "risk": "low",
      "files": ["conformance/rust/cases/vuln-dependency/Cargo.toml", "conformance/rust/cases/vuln-dependency/deny.toml", "conformance/rust/cases/vuln-dependency/src/lib.rs", "conformance/rust/cases/vuln-dependency/case.toml", "conformance/rust/cases/forbidden-license/Cargo.toml", "conformance/rust/cases/forbidden-license/deny.toml", "conformance/rust/cases/forbidden-license/src/lib.rs", "conformance/rust/cases/forbidden-license/case.toml", "conformance/rust/cases/forbidden-license/vendor/copyleft-dep/Cargo.toml", "conformance/rust/cases/forbidden-license/vendor/copyleft-dep/src/lib.rs"], "deps": ["T1"],
      "behaviors": ["cargo-deny rejects a dependency carrying a RUSTSEC advisory", "cargo-deny rejects an AGPL dependency against a permissive allow-list"],
      "tests": 0,
      "done": "python3 conformance/run.py --case vuln-dependency && python3 conformance/run.py --case forbidden-license && ! git ls-files --error-unmatch conformance/rust/cases/vuln-dependency/Cargo.lock 2>/dev/null"
    },
    {
      "id": "T5", "title": "Reusable Rust CI workflow", "tier": "mid", "code": "prose", "risk": "medium",
      "files": [".github/workflows/rust-ci.yml"], "deps": [],
      "behaviors": ["exposes fmt/clippy/test/deny gates with working defaults", "every command input is optional and skippable with an empty string", "runs against a subdirectory via working-directory"],
      "tests": 0,
      "done": "python3 -c \"import yaml; d=yaml.safe_load(open('.github/workflows/rust-ci.yml')); assert 'concurrency' in d; i=d['on']['workflow_call']['inputs']; assert all(not v.get('required') for v in i.values()), 'all inputs must be optional'; assert 'working-directory' in i\" && grep -qE 'dtolnay/rust-toolchain@[0-9a-f]{40} # ' .github/workflows/rust-ci.yml && grep -qE 'Swatinem/rust-cache@[0-9a-f]{40} # ' .github/workflows/rust-ci.yml && grep -qE 'EmbarkStudios/cargo-deny-action@[0-9a-f]{40} # ' .github/workflows/rust-ci.yml"
    },
    {
      "id": "T6", "title": "Wire conformance into self-check and Renovate", "tier": "cheap", "code": "complete", "risk": "low",
      "files": [".github/workflows/self-check.yml", "renovate.json"], "deps": ["T1", "T5"],
      "behaviors": ["this repo's own CI runs the conformance suite on every PR"],
      "tests": 0,
      "done": "python3 -c \"import yaml; d=yaml.safe_load(open('.github/workflows/self-check.yml')); assert 'conformance' in d['jobs']\" && python3 -m json.tool renovate.json > /dev/null && grep -q 'conformance' renovate.json && bash scripts/validate.sh"
    }
  ]
}
```
