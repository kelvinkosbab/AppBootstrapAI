---
description: Writing GitHub Actions workflows for Apple and Android apps and libraries — least-privilege tokens, pinned actions, no untrusted input in shell, pull_request_target safety, checks that can actually fail, concurrency and timeouts, Node 24 action runtimes, pinned Xcode and JDK, SPM and Gradle caching, macOS runner cost, secrets, required checks, and Dependabot for actions
globs: ".github/workflows/*.{yml,yaml},.github/actions/**,.github/dependabot.{yml,yaml}"
paths:
  - ".github/workflows/*.{yml,yaml}"
  - ".github/actions/**"
  - ".github/dependabot.{yml,yaml}"
must:
  - "Set `permissions:` explicitly (top-level `contents: read`), granting more only to the job that needs it."
  - "Pin third-party actions to a full commit SHA with a version comment; keep them current with Dependabot."
  - "Never interpolate `${{ github.event.* }}` titles, bodies, branch names, or comments into `run:`; pass them through `env:`."
  - "Never check out or run PR code in a `pull_request_target` or `workflow_run` job that has secrets or write access."
  - "Every job has `timeout-minutes`; PR workflows use `concurrency` with `cancel-in-progress`."
---

# GitHub Actions Workflows

A workflow runs with a token that can write to the repo and with your signing secrets, on every PR, including ones from strangers. Most incidents come from four habits: broad tokens, unpinned third-party actions, untrusted text in shell, and running fork code with secrets. The rest of this rule keeps Apple and Android CI fast and predictable. The `github-actions-pro` skill writes, audits, and hardens workflows in depth; `github-ci-ops-pro` runs CI day to day (reruns, caches, secrets, runners, cost, incidents); `github-workflow-pro` triages a failed check on a PR; `beta-deployment-pro` covers release pipelines.

## Security

- **Least privilege.** Top-level `permissions: contents: read`; jobs add only what they need (`pull-requests: write` to comment, `contents: write` to publish a release, `id-token: write` for OIDC). Set the repo's default workflow token to read-only.
- **Pin actions.** Third-party actions use a full 40-character SHA with the tag in a comment: `uses: gradle/actions/setup-gradle@<full-commit-sha> # v4`, copying the SHA from the release's tag. A tag can be moved to malicious code; a SHA can't. GitHub-owned `actions/*` may use a major tag, though SHAs are safer still. Dependabot's `github-actions` ecosystem updates both.
- **No script injection.** Issue and PR titles, bodies, branch names (`github.head_ref`), commit messages, labels, and comments are attacker-controlled. Expressions are substituted before the shell runs, so this executes the title:

  ```yaml
  - run: echo "${{ github.event.pull_request.title }}"   # ❌ injection
  - env:
      PR_TITLE: ${{ github.event.pull_request.title }}
    run: echo "$PR_TITLE"                                  # ✅ data, not code
  ```

- **`pull_request_target` and `workflow_run`** run with secrets and a write token in the base repo's context. Never check out the PR head (`ref: ${{ github.event.pull_request.head.sha }}`) and build or test it there. Use plain `pull_request` for building PR code; reserve `pull_request_target` for labeling or commenting without checking out code.
- **Secrets**: reference them only in the steps that need them, via `env:`, never echo them, and never write them to artifacts or caches. Decode signing material to `$RUNNER_TEMP` and delete it in an `always()` step. Fork PRs and Dependabot PRs get no secrets; jobs that need signing skip them with an `if:`, not by failing.
- **Prefer OIDC** (`id-token: write`) over long-lived cloud keys where the provider supports it.
- `actions/checkout` with `persist-credentials: false` unless a later step pushes.
- Gate release jobs behind an `environment:` with required reviewers when publishing to stores or Maven Central.

## Reliability and cost

- **A gate must be able to fail.** No `continue-on-error: true`, `|| true`, or `|| exit 0` on checks; `set -o pipefail` when piping `xcodebuild` or Gradle through `tee` / `xcbeautify`; "is it up to date" scripts end in `git diff --exit-code`. Prove a new gate by breaking it once on a branch.
- **Timeouts**: the default is 6 hours. Set `timeout-minutes` per job (a hung simulator burns macOS minutes, billed at 10× Linux on private repos).
- **Concurrency**: cancel superseded PR runs; never cancel release runs midway.

  ```yaml
  concurrency:
    group: ${{ github.workflow }}-${{ github.ref }}
    cancel-in-progress: ${{ github.event_name == 'pull_request' }}
  ```

- **Run on Linux when you can.** Android builds, Kotlin tests, ktlint, detekt, and pure-Swift `swift test` (in a `swift:` container) run on `ubuntu-latest`; keep macOS for Xcode builds, simulators, and Apple-only APIs.
- **Path filters** (`paths:` / `paths-ignore:`) keep docs-only changes from running device tests. A required check that's filtered out stays pending, so add an always-running gate job and make that the required check.
- **Pin the toolchain.** Use a fixed runner image (`macos-15`, not `macos-latest`) and select Xcode explicitly (`sudo xcode-select -s /Applications/Xcode_<version>.app`, or a setup action). Pin the JDK (`actions/setup-java` with `distribution: temurin`, `java-version: 17` or what AGP requires).
- **Cache dependencies, not build outputs you don't control.** Gradle: `gradle/actions/setup-gradle` (handles caching and the configuration cache). SPM: `actions/cache` on `.build` and `~/Library/Caches/org.swift.swiftpm`, keyed on `Package.resolved`. Don't cache `DerivedData` across Xcode versions.
- **Upload what you need to debug failures**: `.xcresult` bundles, Gradle test reports, lint SARIF, with `if: failure()` and a short `retention-days`.
- **Reuse instead of copying**: shared steps go in a composite action (`.github/actions/<name>/action.yml`); shared jobs in a reusable workflow (`on: workflow_call`).
- **Write step summaries** (`>> "$GITHUB_STEP_SUMMARY"`) for coverage or size numbers instead of commenting on every PR.

## Structure

- One workflow per concern (`ci.yml` for PR checks, `release.yml` for tags, `nightly.yml` for slow suites), each with a clear `name:` because required checks are matched by job name. Renaming a job breaks branch protection until it's updated.
- Trigger PR checks on `pull_request` and pushes to the default branch; don't run the same job on both `push` and `pull_request` for every branch.
- Shell steps use `set -euo pipefail` (the default `bash` shell already sets `-e`) and quote variables.
- Events created with the default `GITHUB_TOKEN` don't trigger other workflows. A bot PR opened with it (`create-pull-request`, `gh pr create`) gets no CI; use a GitHub App token (`actions/create-github-app-token`).
- **Keep runtimes current.** JavaScript actions run on Node 24 since Node 20 left the hosted runners (September 2026): use first-party Node 24 majors (`checkout`/`cache`/`setup-java`/`setup-node` v5+, `upload-artifact`/`download-artifact` v6+). Write outputs to `$GITHUB_OUTPUT`, not `::set-output`.
- Lint workflows with `actionlint`; `zizmor` checks for the security issues above.

## Example: Android PR check

```yaml
name: Android CI
on:
  pull_request:
    paths: ["android/**", "gradle/**", ".github/workflows/android.yml"]
  push:
    branches: [main]
permissions:
  contents: read
concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
jobs:
  check:
    runs-on: ubuntu-24.04
    timeout-minutes: 30
    steps:
      - uses: actions/checkout@v5
        with: { persist-credentials: false }
      - uses: actions/setup-java@v5
        with: { distribution: temurin, java-version: 17 }
      - uses: gradle/actions/setup-gradle@<full-commit-sha> # v5 (third-party: pin the SHA)
      - run: ./gradlew ktlintCheck detekt lintDebug testDebugUnitTest
```

## Dependabot for actions

`.github/dependabot.yml` includes `package-ecosystem: github-actions` (weekly, grouped) alongside `swift`, `gradle`, and `bundler` for fastlane. Pinned SHAs without Dependabot rot into unpatched versions. See `github-workflow-pro`'s `references/repo-setup.md` for a full file.
