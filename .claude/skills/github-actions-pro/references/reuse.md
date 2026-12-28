# Reuse: Composite Actions, Reusable Workflows, Matrices

Copy-pasted setup drifts: one workflow gets the new Xcode, the other doesn't. Pick the smallest reuse unit that removes the duplication.

| Duplication | Use |
| --- | --- |
| The same few setup steps in several jobs (select Xcode, set up JDK + Gradle, boot a simulator) | **Composite action** in `.github/actions/<name>/action.yml` |
| The same whole job or pipeline in several workflows or repos | **Reusable workflow** (`on: workflow_call`) |
| The same job across OS versions, API levels, schemes, or modules | **Matrix** |

## Composite action

```yaml
# .github/actions/setup-xcode/action.yml
name: Set up Xcode
description: Selects the pinned Xcode and prints its version
inputs:
  xcode-version:
    description: Xcode version installed on the runner image
    required: true
runs:
  using: composite
  steps:
    - shell: bash
      env:
        XCODE_VERSION: ${{ inputs.xcode-version }}
      run: |
        set -euo pipefail
        sudo xcode-select -s "/Applications/Xcode_${XCODE_VERSION}.app"
        xcodebuild -version
```

```yaml
      - uses: actions/checkout@<sha> # v5
      - uses: ./.github/actions/setup-xcode
        with: { xcode-version: "26.2" }
```

- Every `run:` step in a composite action needs `shell:`.
- Inputs reach scripts through `env:`, never by `${{ inputs.x }}` inside `run:` (same injection rule as workflows).
- A local action (`./…`) needs the checkout first. It's pinned implicitly by the commit being tested.

## Reusable workflow

```yaml
# .github/workflows/android-check.yml
on:
  workflow_call:
    inputs:
      module:
        type: string
        required: true
    secrets:
      FIREBASE_TOKEN:
        required: false
permissions:
  contents: read
jobs:
  check:
    runs-on: ubuntu-24.04
    timeout-minutes: 30
    steps:
      - uses: actions/checkout@<sha> # v5
        with: { persist-credentials: false }
      - env:
          MODULE: ${{ inputs.module }}
        run: ./gradlew ":${MODULE}:check"
```

```yaml
# caller
jobs:
  tasks:
    uses: ./.github/workflows/android-check.yml
    with: { module: "feature:tasks:impl" }
```

- Cross-repo callers pin by SHA: `uses: my-org/ci/.github/workflows/android-check.yml@<sha> # v1.4.0`.
- Pass secrets explicitly by name. `secrets: inherit` hands the callee every secret the caller has; use it only for same-org workflows you control.
- The caller's `permissions:` cap the callee's. Set them on the calling job.
- Nesting is limited (10 levels), and one run can call at most 50 reusable workflows; flatten long before either.

## Matrix

```yaml
    strategy:
      fail-fast: false
      matrix:
        api-level: [29, 34]
        include:
          - api-level: 34
            target: google_apis
```

- `fail-fast: false` for test matrices so one leg's failure doesn't hide the others'; keep the default for build matrices where any failure means stop.
- Artifact names must be unique per leg (`name: reports-${{ matrix.api-level }}`).
- Required checks match each leg's generated name (`test (34)`); a gate job (`reliability.md`) is easier to require than every leg.
- A dynamic matrix (`fromJSON(needs.plan.outputs.modules)`) lets a planning job test only the modules a PR changed; keep a full run on `main`.

## Manual and scheduled runs

- `workflow_dispatch` with typed `inputs` (`choice`, `boolean`, `environment`) for manual jobs: a full UI-test run, a nightly re-run, a release dry run. Inputs are untrusted strings in scripts too: pass them via `env:`.
- `schedule:` cron runs on the default branch only, in UTC, and can start late under load. In public repos, scheduled workflows are disabled after 60 days without repository activity; `github-ci-ops-pro` covers re-enabling and monitoring them.
