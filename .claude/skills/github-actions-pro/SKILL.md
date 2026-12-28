---
name: github-actions-pro
description: Writes, reviews, and hardens GitHub Actions workflows for Apple and Android apps and libraries — Xcode, SPM, and Gradle CI pipelines, simulator and emulator tests, caching, matrices, reusable workflows and composite actions, least-privilege tokens, SHA-pinned actions, script injection and pull_request_target safety, checks that can never fail, required-check gates, and migrations off deprecated runtimes and runner images (Node 24, set-output, macOS image retirements). Use when creating or changing a workflow, auditing a repo's CI, hardening Actions security, or CI passes when it shouldn't.
license: MIT
metadata:
  author: AppBootstrapAI contributors
  version: "1.0"
---

A workflow is code that runs with a write token and your secrets on every pull request. This skill writes CI that fails when the code is broken, stays fast on macOS minutes, and can't be turned against the repo. It is the deep companion to the `github-actions.md` rule (the checklist that loads while editing a workflow). Running CI day to day (reruns, caches, secrets, runners, cost, incidents) is `github-ci-ops-pro`; triaging one red check on a PR is `github-workflow-pro`.

## Guardrails

1. **Never weaken a gate to get green.** No `continue-on-error`, `|| true`, removed steps, loosened lint or coverage thresholds, or `if: false` to clear a failure. Fix the cause or report it.
2. **Never add a privileged trigger** (`pull_request_target`, `workflow_run`) that checks out or runs PR code.
3. **Never echo, upload, or cache a secret**, and never move a secret into a job that doesn't need it.
4. **Prove every change runs.** `actionlint` locally, then a real run on a branch or PR. A workflow edit isn't done until a run shows it working, and, for a new gate, shows it failing when it should.
5. **Workflow edits change what other people's PRs run.** Say which checks change and whether branch protection or rulesets need their required-check names updated.

## Pick the mode

- **Write a new pipeline** for an app or library → `references/apple-ci.md` (Xcode, SPM, simulators, signing hand-off) or `references/android-ci.md` (Gradle, emulators, lint, publishing hand-off). Both for a two-platform repo, with path filters (`cross-platform-development.md`).
- **Audit or harden security** → `references/hardening.md`.
- **CI passes when it shouldn't, is slow, or flakes at the workflow level** → `references/reliability.md` (silent failures, gates, concurrency, timeouts, deprecations and migrations).
- **Remove duplication** across workflows or repos → `references/reuse.md` (composite actions, reusable workflows, matrices, `workflow_dispatch`).

## Audit workflow

1. **Inventory**: `ls .github/workflows .github/actions`, then for each workflow its triggers, jobs, runners, secrets used, and which jobs are required checks (`gh api repos/{owner}/{repo}/rules/branches/<default>` or the branch protection API).
2. **Run the linters** if available: `actionlint` (syntax, expressions, shellcheck on `run:`) and `zizmor .github/workflows` (security). `install.sh audit --topic github` covers the high-signal checks without either.
3. **Read each workflow against the checklists**: security (`hardening.md`), then "can this check fail?" (`reliability.md`), then speed and cost.
4. **Prove gates**: for each check that's meant to catch something (lint, generated files up to date, tests), confirm a deliberate breakage would turn it red. A check that can't fail is the worst finding: it gives false confidence.
5. **Fix in small PRs** grouped by concern (pinning, permissions + timeouts + concurrency, gate fixes, runtime upgrades), so each can be reviewed and reverted alone. Separate PRs that touch the same lines get merged into one.

## Writing a workflow: the short version

```yaml
name: CI
on:
  pull_request:
  push:
    branches: [main]
permissions:
  contents: read
concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
jobs:
  test:
    runs-on: ubuntu-24.04
    timeout-minutes: 20
    steps:
      - uses: actions/checkout@<full-commit-sha> # v5
        with: { persist-credentials: false }
      - run: ./scripts/test.sh
```

Then: pin every action to a SHA, pin toolchains (Xcode, JDK, Swift image, Node), cache dependencies, upload failure evidence (`.xcresult`, Gradle reports) on `failure()`, and add Dependabot's `github-actions` ecosystem.

## Output Format

For an audit: findings grouped as **broken gates** (checks that can't fail or don't run on PRs), **security** (token scope, unpinned actions, injection, privileged triggers, secrets), **reliability and cost** (timeouts, concurrency, toolchain pinning, caching, macOS use), and **maintenance** (deprecated runtimes and commands, duplication, missing Dependabot). Each finding: `file:line`, the problem, why it matters, and the before/after YAML. End with the PRs to open, in order.

For a new or changed workflow: the YAML, which checks it adds or renames (so required checks can be updated), and the run that proves it works.
