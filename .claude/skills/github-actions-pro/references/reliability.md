# Reliability: Gates That Fail, Runs That Finish, Workflows That Age Well

## Checks that can never fail

The most damaging CI bug is a green check that would stay green on broken code. Look for:

| Pattern | Why it never fails | Fix |
| --- | --- | --- |
| `continue-on-error: true` on a gate step or job | The failure is recorded and ignored | Remove it. For an advisory job, name it "(advisory)" and keep it out of required checks. |
| `cmd \|\| true`, `cmd \|\| exit 0`, `cmd; exit 0`, `cmd \|\| :` | The exit code is discarded | Remove. If a non-zero code is expected, test for the specific code. |
| `cmd \| tee log`, `cmd \| xcbeautify`, `cmd \| grep …` without `pipefail` | The pipeline's status is the last command's | `set -euo pipefail` at the top of the step, or `shell: bash` (which GitHub runs with `-eo pipefail`). Default `run:` on Linux already uses `bash -e {0}` without pipefail. |
| A "check dirty" script that prints `git diff` and exits 0 | Reports the drift, never fails | `git diff --exit-code` (or `git status --porcelain` + `test -z`). |
| Regenerate-and-compare where CI uses a different generator version than the committed output | Fails on every PR, so people learn to ignore it, or someone adds `\|\| true` | Pin the generator version (e.g. `npm ci` with a lockfile, a fixed CLI version) so CI matches what developers commit. |
| Tests behind `if:` conditions that are never true on PRs (`if: github.event_name == 'push'`) | The gate only runs after merge | Run it on `pull_request`. |
| Path filters on a required workflow | Skipped workflows leave the required check pending, so someone removes it from required | Keep the filter, add an always-running gate job that depends on the real jobs and is the required check (below). |
| Lint baselines or snapshot references regenerated in CI | Accepts whatever the PR did | Generate locally, commit, and review. |
| Matrix job with `fail-fast: false` but the required check is a different job name | The matrix fails, the required check passes | Require the matrix legs or a gate job that `needs:` them. |

Proving a gate: introduce the failure on a throwaway branch (a lint violation, a dirty generated file, a failing assertion) and confirm the check goes red. Do this whenever a gate is added or its script changes.

## Required checks and the gate job

Branch protection and rulesets match checks by job name. Path-filtered or conditional jobs need one stable, always-running job to require:

```yaml
  ci-ok:
    if: always()
    needs: [apple, android, lint]
    runs-on: ubuntu-24.04
    timeout-minutes: 5
    steps:
      - env:
          RESULTS: ${{ join(needs.*.result, ' ') }}
        run: |
          for r in $RESULTS; do
            case "$r" in success|skipped) ;; *) echo "A required job ended: $r"; exit 1;; esac
          done
```

Renaming a job or workflow breaks the required-check match: update the ruleset in the same change.

## Runs that finish

- **`timeout-minutes` on every job** (default 6 hours). Typical: lint 10, unit tests 20–30, emulator or simulator suites 45–60. Steps that can hang (a simulator boot, a network download) get their own `timeout-minutes`.
- **`concurrency`** cancels superseded PR runs. Release and deploy workflows use a fixed group with `cancel-in-progress: false` so two deploys queue instead of racing.
- **Retries** belong around infrastructure (a download, a simulator boot), never around tests. Retrying tests hides flakes; `flaky-tests-pro` decides the policy.
- **Fail early**: cheap checks (lint, format, actionlint) in a fast job; expensive jobs `needs:` it only when you'd rather save minutes than get parallel feedback.

## Bot-created pull requests

Events caused by the default `GITHUB_TOKEN` don't start new workflow runs (except `workflow_dispatch` and `repository_dispatch`). A scheduled job that opens a PR with `peter-evans/create-pull-request` or `gh pr create` using `GITHUB_TOKEN` produces a PR with **no CI**, which then gets merged untested.

Fix: create the PR with a GitHub App token, scoped to the repo and the permissions it needs.

```yaml
      - id: app-token
        uses: actions/create-github-app-token@<sha> # v2
        with:
          app-id: ${{ vars.BOT_APP_ID }}
          private-key: ${{ secrets.BOT_APP_PRIVATE_KEY }}
      - uses: peter-evans/create-pull-request@<sha> # v7
        with:
          token: ${{ steps.app-token.outputs.token }}
```

A fine-grained PAT works but is tied to a person and expires; prefer the App. If neither is possible, have the PR workflow also run on `workflow_dispatch` and dispatch it explicitly after the PR is created.

## Deprecations and migrations

Check each workflow for these when auditing:

- **Node 24 actions runtime.** Node 20 was removed from GitHub-hosted runners on September 23, 2026, and JavaScript actions now run on Node 24. Move first-party actions to their Node 24 majors (`actions/checkout@v5`, `actions/cache@v5`, `actions/setup-java@v5`, `actions/setup-node@v5`, `actions/setup-python@v6`, `actions/upload-artifact@v6`, `actions/download-artifact@v6`, `actions/github-script@v8` or newer) and third-party actions to releases with `runs.using: node24`. Self-hosted runners need runner 2.327.1 or newer, and Node 24 doesn't support macOS 13.4 and earlier.
- **Project Node versions**: `setup-node` with `node-version: 20` or lower builds on an end-of-life Node (20 reached EOL in April 2026). Use the active LTS, or read `.nvmrc` / `package.json` `engines` with `node-version-file`.
- **Workflow commands**: `::set-output` and `::save-state` are deprecated; write to `$GITHUB_OUTPUT` and `$GITHUB_STATE`. `::set-env` and `::add-path` are disabled; use `$GITHUB_ENV` and `$GITHUB_PATH`.
- **Artifact actions v3 and earlier** stopped working in January 2025; v4+ artifacts are immutable per name, so matrix legs need distinct `name:`s and a `merge-multiple: true` download.
- **Runner images**: images are retired on a published schedule (watch the `actions/runner-images` announcements). A pinned `macos-14` keeps working until its retirement date, then jobs fail to start; plan the Xcode move before it.
- **`macos-latest` and `ubuntu-latest`** move to new images on their own schedule. Pin macOS always (it changes the default Xcode); pinning Ubuntu is recommended for reproducibility.

## Speed (what to look at first)

1. Is macOS doing Linux work? (Package tests, lint, Kotlin.)
2. Are dependencies cached and is the cache hit rate high? (`github-ci-ops-pro` shows how to check.)
3. Are docs-only changes running device tests? (Path filters + gate job.)
4. Are superseded runs cancelled? (`concurrency`.)
5. Is one long job doing work that could run as parallel jobs or matrix legs?
