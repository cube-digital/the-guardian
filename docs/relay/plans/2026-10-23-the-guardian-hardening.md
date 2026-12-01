# The Guardian Hardening Plan

**Goal:** Fix the one real defect and the prioritized DevOps/QA gaps found in the repo review, without changing any reusable workflow's public `workflow_call` contract.
**Spec:** this review itself (docs/relay/plans/2026-10-23-the-guardian-hardening.md is self-contained; no separate spec file)
**Architecture:** The Guardian ships reusable GitHub Actions workflows, policies, and onboarding docs consumed by other repos. All changes here are additive or corrective — docs, new CI-only files, and non-breaking edits to the 5 existing reusable workflows. Nothing changes an existing `workflow_call` input name or default.

## Global Constraints

- Every new or tightened security check (CodeQL queries, Semgrep rulesets) must stay advisory (cannot fail a job) unless the task explicitly says otherwise — match the repo's existing rollout pattern (Codex review, Scorecard, dependency-review all shipped non-blocking first).
- Never fabricate a commit SHA. Resolve third-party action pins at execution time with `gh api repos/<owner>/<repo>/commits/<tag> --jq '.sha'` (falls back to `git ls-remote https://github.com/<owner>/<repo> refs/tags/<tag>` if `gh` is unavailable) and confirm the result is a 40-character hex string before using it.
- Do not rename or remove any existing `workflow_call` input, default, or output in `.github/workflows/*.yml`.
- After editing any YAML or JSON file in this repo, validate it with `bash scripts/validate.sh` once T2 has landed (T2 is independent and has no deps, so it should land in the same wave).

## Review Focus

- Does the new self-check workflow (T2) itself pass actionlint/yamllint against the files it's meant to validate — i.e. does it dogfood cleanly?
- Does every SHA pinned in T4 actually correspond to the tag comment next to it (no copy-paste mismatch between action and SHA)?
- Is T6's extra Semgrep ruleset genuinely unable to fail the job (`continue-on-error: true` present, separate SARIF category), so it can't silently become a new blocking gate for every consuming repo?
- Does T3's `docker-ecs-release.yml` concurrency group key avoid serializing unrelated environments (dev/staging/production) against each other?

## Tasks

### T1: Fix WRAPPER_GENERATION_GUIDE.md drift from the real Codex review workflow

`docs/the-guardian/WRAPPER_GENERATION_GUIDE.md` currently tells the AI generator to emit a wrapper calling a workflow, secret, and policy path that don't exist in this repo. Bring it in line with the real `.github/workflows/codex-pr-review.yml` (and with `README.md`, which already has it right).

Make these exact edits:

1. In the `## Expected Directory Tree` section, change:
   - `ai-review/` → `codex/` (the directory under `.github/`)
   - `review-policy.yml` stays under the renamed dir, i.e. the tree shows `codex/review-policy.yml`
   - `ai-review.yml` → `codex-review.yml` (under `workflows/`)
   - In the platform-prefixed alternative-names list, `.github/workflows/platform-ai-review.yml` → `.github/workflows/platform-codex-review.yml`

2. In `## Step 6: Generate AI Review Policy`, change "Create: `.github/ai-review/review-policy.yml`" → "Create: `.github/codex/review-policy.yml`".

3. In `## Step 7: Generate Workflow Wrappers` → `### AI PR Review`:
   - "Create: `.github/workflows/ai-review.yml`" → "Create: `.github/workflows/codex-review.yml`"
   - In the example YAML: job key `ai-review:` → `codex-review:`
   - `uses: cube-digital/the-guardian/.github/workflows/ai-pr-review.yml@v1` → `uses: cube-digital/the-guardian/.github/workflows/codex-pr-review.yml@v1`
   - `review-policy-file: .github/ai-review/review-policy.yml` → `review-policy-file: .github/codex/review-policy.yml`
   - `secrets:\n      AI_PROVIDER_API_KEY: ${{ secrets.AI_PROVIDER_API_KEY }}` → `secrets:\n      OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}`

4a. **Ruling (added after lane-a flagged it BLOCKED):** there is a second stale occurrence at `## Mental Model`: "the AI review step reads the project's AGENTS.md and `.github/ai-review/review-policy.yml`" — fix this one too, same substitution (`.github/ai-review/review-policy.yml` → `.github/codex/review-policy.yml`). The done-check below was also revised: the original blanket `! grep -q 'AI_PROVIDER_API_KEY'` conflicted with edit 4's own `rg` pattern needing that literal string, so it's replaced with a check on the full stale path instead.

4. In `## Step 9: Validate Generated Files`, extend the stale-name search command so this exact drift is caught automatically next time. Change:
   ```
   rg -n "Qodo|qodo|CodeRabbit|coderabbit|engineering-platform|reusable-ai-review|reusable-python|reusable-security|reusable-docker|trivy-scan-path|package-manager|coverage-command" .
   ```
   to:
   ```
   rg -n "Qodo|qodo|CodeRabbit|coderabbit|engineering-platform|reusable-ai-review|reusable-python|reusable-security|reusable-docker|trivy-scan-path|package-manager|coverage-command|ai-pr-review\.yml|AI_PROVIDER_API_KEY|ai-review/review-policy" .
   ```

### T2: Self-check CI for The Guardian's own files

The repo that gates every other repo's merges currently runs zero checks on itself. Add a validation script plus a workflow that runs it.

Create `scripts/validate.sh` (executable, `chmod +x`):

```bash
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== YAML syntax =="
find . -path ./.git -prune -o \( -name '*.yml' -o -name '*.yaml' \) -print | while read -r f; do
  python3 -c "import yaml,sys; yaml.safe_load(open(sys.argv[1]))" "$f"
done

echo "== JSON syntax =="
find . -path ./.git -prune -o -name '*.json' -print | while read -r f; do
  python3 -m json.tool "$f" > /dev/null
done

if command -v actionlint >/dev/null 2>&1; then
  echo "== actionlint =="
  actionlint
else
  echo "actionlint not installed locally; skipping (CI runs it via reviewdog/action-actionlint)."
fi

if command -v yamllint >/dev/null 2>&1; then
  echo "== yamllint =="
  yamllint -d relaxed .github/workflows policies
else
  echo "yamllint not installed locally; skipping (CI installs and runs it)."
fi

echo "All checks passed."
```

Create `.github/workflows/self-check.yml`:

```yaml
name: Self Check

on:
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read

concurrency:
  group: guardian-self-check-${{ github.ref }}
  cancel-in-progress: true

jobs:
  actionlint:
    name: Actionlint
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - name: Checkout
        uses: actions/checkout@v4
        with:
          persist-credentials: false

      - name: Run actionlint
        uses: reviewdog/action-actionlint@v1
        with:
          fail_level: error

  lint-config:
    name: Lint YAML/JSON policies
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - name: Checkout
        uses: actions/checkout@v4
        with:
          persist-credentials: false

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.13"

      - name: Install yamllint
        run: pip install yamllint

      - name: Run validation script
        run: bash scripts/validate.sh

  renovate-config:
    name: Validate Renovate config
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - name: Checkout
        uses: actions/checkout@v4
        with:
          persist-credentials: false

      - name: Set up Node
        uses: actions/setup-node@v4
        with:
          node-version: "20"

      - name: Validate renovate-base.json
        run: npx --yes --package renovate -- renovate-config-validator policies/renovate-base.json
```

### T3: Add concurrency groups to the 5 reusable workflows

Add a top-level `concurrency:` block (sibling of `on:` and `jobs:`) to each reusable workflow, right after the closing of the `on:` block. Exact values (not `github.workflow`, since that context resolves to the *caller's* workflow name for a `workflow_call`-triggered run and would collide across different reusable workflows invoked by the same caller):

- `.github/workflows/python-django-ci.yml`:
  ```yaml
  concurrency:
    group: guardian-django-ci-${{ github.ref }}
    cancel-in-progress: true
  ```
- `.github/workflows/security.yml`:
  ```yaml
  concurrency:
    group: guardian-security-${{ github.ref }}
    cancel-in-progress: true
  ```
- `.github/workflows/codex-pr-review.yml`:
  ```yaml
  concurrency:
    group: guardian-codex-pr-review-${{ github.event.pull_request.number || github.ref }}
    cancel-in-progress: true
  ```
- `.github/workflows/scorecard.yml`:
  ```yaml
  concurrency:
    group: guardian-scorecard-${{ github.ref }}
    cancel-in-progress: true
  ```
- `.github/workflows/docker-ecs-release.yml`:
  ```yaml
  concurrency:
    group: guardian-docker-ecs-release-${{ inputs.environment }}-${{ github.ref }}
    cancel-in-progress: false
  ```
  `cancel-in-progress` is `false` here deliberately: canceling a mid-flight ECS deploy can leave the service in a half-updated state. The group still serializes repeated runs for the same environment+ref so they queue instead of racing.

### T4: Consistent action-pinning policy

Decision: GitHub-first-party actions (`actions/*`, `github/codeql-action/*`) stay on major-version tags — Renovate's existing `github-actions` group keeps them current. Every other third-party action gets pinned to a full commit SHA with the tracked tag in a trailing comment, matching the precedent already set for `openai/codex-action` in `codex-pr-review.yml`.

For each action below, resolve its current commit SHA with `gh api repos/<owner>/<repo>/commits/<tag> --jq '.sha'` (confirm the result is 40 hex characters), then replace `uses: <owner>/<repo>@<tag>` with `uses: <owner>/<repo>@<sha> # <tag>`:

- `.github/workflows/python-django-ci.yml`: `astral-sh/setup-uv@v4`
- `.github/workflows/docker-ecs-release.yml`: `aws-actions/configure-aws-credentials@v4` (2 occurrences), `aws-actions/amazon-ecr-login@v2`, `docker/setup-buildx-action@v3`, `docker/build-push-action@v6`
- `.github/workflows/security.yml`: `aquasecurity/trivy-action@0.24.0`
- `.github/workflows/scorecard.yml`: `ossf/scorecard-action@v2.4.0`

Do not touch `openai/codex-action` (already SHA-pinned) or any `actions/*` / `github/codeql-action/*` reference.

To keep SHA pins from becoming a stale maintenance trap, add the `"helpers:pinGitHubActionDigests"` preset to `policies/renovate-base.json`'s `extends` array (append after `":separateMajorReleases"`), so Renovate keeps these digests current automatically while preserving the tag comment.

Document the policy in `README.md`: add a new `## Action Pinning Policy` section right before the existing `## Versioning` section:

```markdown
## Action Pinning Policy

- GitHub-first-party actions (`actions/*`, `github/codeql-action/*`) stay on major-version tags (e.g. `@v4`). Renovate's `github-actions` group keeps them current.
- Every other third-party action is pinned to a full commit SHA, with the tracked tag noted in a trailing comment (e.g. `docker/build-push-action@<sha> # v6`). Renovate's `helpers:pinGitHubActionDigests` preset keeps these digests current automatically.
```

### T5: Drop the mutable `:latest` tag in docker-ecs-release.yml

Deploy already references the short-SHA tag (`needs.manifest.outputs.short-sha`), never `:latest`. In the "Build and push" step of `.github/workflows/docker-ecs-release.yml`, change:

```yaml
          tags: |
            ${{ inputs.ecr-registry }}/${{ matrix.repository }}:${{ needs.manifest.outputs.short-sha }}
            ${{ inputs.ecr-registry }}/${{ matrix.repository }}:latest
```

to:

```yaml
          tags: ${{ inputs.ecr-registry }}/${{ matrix.repository }}:${{ needs.manifest.outputs.short-sha }}
```

### T6: Strengthen CodeQL and Semgrep in security.yml, advisory-only

In `.github/workflows/security.yml`:

1. CodeQL — add `queries: security-extended` to the init step (CodeQL findings already only populate the Security tab, never fail the job, so this is purely additive):
   ```yaml
         - name: Initialize CodeQL
           uses: github/codeql-action/init@v3
           with:
             languages: ${{ matrix.language }}
             queries: security-extended
   ```

2. Semgrep — layer `p/owasp-top-ten` as a **second, non-blocking** scan so it cannot turn into a surprise new gate for any consuming repo. Replace the single "Run Semgrep" + "Upload SARIF" steps with:
   ```yaml
         - name: Run Semgrep (configured ruleset)
           run: semgrep ci --config "${{ inputs.semgrep-config }}" --sarif --output semgrep.sarif

         - name: Run Semgrep (OWASP Top Ten, advisory)
           continue-on-error: true
           run: semgrep ci --config p/owasp-top-ten --sarif --output semgrep-owasp.sarif

         - name: Upload SARIF
           if: always()
           uses: github/codeql-action/upload-sarif@v3
           with:
             sarif_file: semgrep.sarif

         - name: Upload OWASP SARIF
           if: always()
           uses: github/codeql-action/upload-sarif@v3
           with:
             sarif_file: semgrep-owasp.sarif
             category: semgrep-owasp-top-ten
   ```
   The `continue-on-error: true` step must keep the job's overall conclusion unaffected even when `semgrep ci` exits non-zero on the OWASP pack's findings.

### T7: Add CODEOWNERS

Create `.github/CODEOWNERS`:

```
# Code owners for The Guardian.
# Replace @cube-digital/platform-engineering with the real team handle before merging.

# Default owners for everything in this repo.
*                               @cube-digital/platform-engineering

# Extra scrutiny on the files that gate every consuming repo's merges.
/.github/workflows/             @cube-digital/platform-engineering
/policies/                      @cube-digital/platform-engineering
/docs/the-guardian/             @cube-digital/platform-engineering
```

Flag clearly in the task's final report that `@cube-digital/platform-engineering` is a placeholder team handle and must be confirmed against the real GitHub team before this is relied on.

### T8: QA docs — suite-maintenance companion and a critical-test-plan template

1. Append to the end of `docs/the-guardian/QA_TEST_GENERATION_GUIDE.md` (after the existing `## Pre-Flight Checklist` section):

   ```markdown
   ---

   ## Phase 6 — Maintaining the Suite

   Generation is not the end state. Once a project is onboarded, apply this phase on every subsequent change:

   - **Quarantine, don't delete, a flaky test.** Mark it skipped with a linked issue and a deadline; a flaky test that's silently deleted takes its Tier 1 coverage with it.
   - **Re-tier on change, not on a schedule.** When a PR touches a Tier 1 surface (Phase 1), confirm its existing tests still cover the new behavior before merging — don't wait for a quarterly audit.
   - **Watch for coverage drift**, not just coverage percentage: a new endpoint, webhook, or background job added without a corresponding entry in `.github/testing/critical-test-plan.md` is a gap, even if the overall coverage number held steady.
   - **Treat `.github/testing/critical-test-plan.md` as a living document.** Update it in the same PR that adds or removes a Tier 1 surface; a stale plan is worse than no plan because it's trusted.
   - **Periodically sanity-check the suite's bug-catching power**: revert a recent real fix locally and confirm its test fails; if it doesn't, the regression test for that fix is missing or weak.
   ```

2. Create `docs/the-guardian/templates/critical-test-plan.md`:

   ```markdown
   # Critical Test Plan

   <!-- Copy this file to .github/testing/critical-test-plan.md in the project repository and fill it in. -->

   Generated by: <date, AI model/session that generated it>
   Last reviewed by a human: <date, reviewer>

   ## Tier 1 Surfaces

   | Surface | Why it's Tier 1 | Files | Tests | Status |
   |---|---|---|---|---|
   | <e.g. login/session> | <blast radius if broken> | <paths> | <test file paths> | covered / gap |

   ## Tier 2 Surfaces

   | Surface | Files | Tests | Status |
   |---|---|---|---|
   | | | | |

   ## Known Gaps

   - <surface> — <why it's not covered yet> — <tracking issue>

   ## Human-Confirmed TODOs

   - <follow-up test work the team agreed to do later, with owner and rough timeframe>
   ```

3. In `docs/the-guardian/onboarding.md`, after step 2 ("Use it in an AI model session with full context of this repository to generate committed tests and, when useful, `.github/testing/critical-test-plan.md`."), add a new sentence: "A starting skeleton for that file is at `docs/the-guardian/templates/critical-test-plan.md` — copy it into the project repo rather than inventing the structure each time."

```relay-plan
{
  "slug": "the-guardian-hardening",
  "suite": "bash scripts/validate.sh",
  "tasks": [
    {
      "id": "T1", "title": "Fix WRAPPER_GENERATION_GUIDE.md drift", "tier": "cheap", "code": "complete", "risk": "low",
      "files": ["docs/the-guardian/WRAPPER_GENERATION_GUIDE.md"], "deps": [],
      "behaviors": [], "tests": 0,
      "done": "grep -q 'workflows/codex-pr-review.yml@v1' docs/the-guardian/WRAPPER_GENERATION_GUIDE.md && grep -q 'OPENAI_API_KEY' docs/the-guardian/WRAPPER_GENERATION_GUIDE.md && grep -q '.github/codex/review-policy.yml' docs/the-guardian/WRAPPER_GENERATION_GUIDE.md && ! grep -q 'workflows/ai-pr-review.yml' docs/the-guardian/WRAPPER_GENERATION_GUIDE.md && ! grep -q '.github/ai-review/review-policy.yml' docs/the-guardian/WRAPPER_GENERATION_GUIDE.md"
    },
    {
      "id": "T2", "title": "Self-check CI for The Guardian's own files", "tier": "cheap", "code": "complete", "risk": "low",
      "files": ["scripts/validate.sh", ".github/workflows/self-check.yml"], "deps": [],
      "behaviors": [], "tests": 0,
      "done": "bash scripts/validate.sh"
    },
    {
      "id": "T3", "title": "Concurrency groups on the 5 reusable workflows", "tier": "cheap", "code": "complete", "risk": "medium",
      "files": [".github/workflows/python-django-ci.yml", ".github/workflows/security.yml", ".github/workflows/codex-pr-review.yml", ".github/workflows/scorecard.yml", ".github/workflows/docker-ecs-release.yml"], "deps": [],
      "behaviors": [], "tests": 0,
      "done": "for f in python-django-ci security codex-pr-review scorecard docker-ecs-release; do python3 -c \"import yaml; d=yaml.safe_load(open('.github/workflows/$f.yml')); assert 'concurrency' in d\" || exit 1; done && grep -q 'cancel-in-progress: false' .github/workflows/docker-ecs-release.yml"
    },
    {
      "id": "T4", "title": "Consistent third-party action pinning", "tier": "mid", "code": "prose", "risk": "medium",
      "files": [".github/workflows/python-django-ci.yml", ".github/workflows/docker-ecs-release.yml", ".github/workflows/security.yml", ".github/workflows/scorecard.yml", "policies/renovate-base.json", "README.md"], "deps": ["T3"],
      "behaviors": [], "tests": 0,
      "done": "grep -qE 'astral-sh/setup-uv@[0-9a-f]{40} # ' .github/workflows/python-django-ci.yml && grep -qE 'aws-actions/configure-aws-credentials@[0-9a-f]{40} # ' .github/workflows/docker-ecs-release.yml && grep -qE 'aws-actions/amazon-ecr-login@[0-9a-f]{40} # ' .github/workflows/docker-ecs-release.yml && grep -qE 'docker/setup-buildx-action@[0-9a-f]{40} # ' .github/workflows/docker-ecs-release.yml && grep -qE 'docker/build-push-action@[0-9a-f]{40} # ' .github/workflows/docker-ecs-release.yml && grep -qE 'aquasecurity/trivy-action@[0-9a-f]{40} # ' .github/workflows/security.yml && grep -qE 'ossf/scorecard-action@[0-9a-f]{40} # ' .github/workflows/scorecard.yml && grep -q 'pinGitHubActionDigests' policies/renovate-base.json && grep -q 'Action Pinning Policy' README.md"
    },
    {
      "id": "T5", "title": "Drop mutable :latest tag in docker-ecs-release.yml", "tier": "cheap", "code": "complete", "risk": "low",
      "files": [".github/workflows/docker-ecs-release.yml"], "deps": ["T4"],
      "behaviors": [], "tests": 0,
      "done": "! grep -q ':latest' .github/workflows/docker-ecs-release.yml && grep -q 'short-sha' .github/workflows/docker-ecs-release.yml"
    },
    {
      "id": "T6", "title": "Strengthen CodeQL/Semgrep in security.yml, advisory-only", "tier": "cheap", "code": "complete", "risk": "low",
      "files": [".github/workflows/security.yml"], "deps": ["T4"],
      "behaviors": [], "tests": 0,
      "done": "grep -q 'queries: security-extended' .github/workflows/security.yml && grep -q 'p/owasp-top-ten' .github/workflows/security.yml && grep -q 'continue-on-error: true' .github/workflows/security.yml && grep -q 'semgrep-owasp-top-ten' .github/workflows/security.yml"
    },
    {
      "id": "T7", "title": "Add CODEOWNERS", "tier": "cheap", "code": "complete", "risk": "low",
      "files": [".github/CODEOWNERS"], "deps": [],
      "behaviors": [], "tests": 0,
      "done": "test -f .github/CODEOWNERS && grep -q 'cube-digital' .github/CODEOWNERS"
    },
    {
      "id": "T8", "title": "QA docs: suite-maintenance phase and critical-test-plan template", "tier": "cheap", "code": "complete", "risk": "low",
      "files": ["docs/the-guardian/QA_TEST_GENERATION_GUIDE.md", "docs/the-guardian/templates/critical-test-plan.md", "docs/the-guardian/onboarding.md"], "deps": [],
      "behaviors": [], "tests": 0,
      "done": "grep -q 'Phase 6' docs/the-guardian/QA_TEST_GENERATION_GUIDE.md && test -f docs/the-guardian/templates/critical-test-plan.md && grep -q 'templates/critical-test-plan.md' docs/the-guardian/onboarding.md"
    }
  ]
}
```
