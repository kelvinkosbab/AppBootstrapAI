# Runs and Debugging

## Finding runs

```bash
gh run list --workflow ci.yml --branch main --limit 20
gh run list --status failure --limit 20 --json databaseId,workflowName,headBranch,event,url
gh run list --commit <sha>                       # every run for a commit
gh run view <run-id>                             # jobs and steps with status
gh run view <run-id> --json jobs --jq '.jobs[] | {name, conclusion, startedAt, completedAt}'
gh run watch <run-id> --exit-status              # follow a run; non-zero exit if it fails
```

Logs:

```bash
gh run view <run-id> --log-failed                # failing steps only
gh run view <run-id> --job <job-id> --log > "$TMPDIR/job.log"
gh run download <run-id> -n <artifact-name> -D "$TMPDIR/artifacts"
```

Write large logs to a file and search them; read the first error, not the last line.

## Re-running and cancelling

```bash
gh run rerun <run-id> --failed          # only failed jobs (and their dependents)
gh run rerun <run-id> --job <job-id>    # one job
gh run rerun <run-id> --debug           # with runner and step debug logging
gh run cancel <run-id>
```

- A re-run uses the **same commit and workflow file** as the original run. After changing the workflow, push a new commit (or dispatch) instead.
- Re-runs reuse the original event's context, including `github.event` and the actor's permissions at the time, but read secrets as they are now.
- Re-run attempts are numbered (`gh api repos/{owner}/{repo}/actions/runs/<id>/attempts/<n>`); look at every attempt before calling something flaky.

## Debug logging

- One run: `gh run rerun <run-id> --debug`, or "Re-run with debug logging" in the UI.
- Persistently: set repo variables (or secrets) `ACTIONS_STEP_DEBUG=true` and `ACTIONS_RUNNER_DEBUG=true`. Remove them when done; debug logs are verbose and can print more of the environment.
- Inside a step: `echo "::debug::message"` shows only with debug on. `::group::` / `::endgroup::` fold long output. `$GITHUB_STEP_SUMMARY` is the place for a human-readable result.
- Print context to debug a condition without leaking secrets: `echo '${{ toJSON(github.event_name) }}'`, not `toJSON(github)` or `toJSON(secrets)`.

## Running workflows by hand

```bash
gh workflow run ui-tests.yml --ref main -f device="iPhone 17" -f full=true
gh run list --workflow ui-tests.yml --limit 1     # find the run it started
```

Only workflows with `on: workflow_dispatch` can be dispatched; inputs must match the declared types.

Running locally with `act` helps for shell logic on Linux jobs, but it doesn't emulate macOS runners, hosted runner images, caches, OIDC, or GitHub's permission model. Treat a local pass as a hint and confirm on GitHub.

## "The workflow didn't run"

Check in this order:

1. **Disabled?** `gh workflow list --all` shows `disabled_manually` or `disabled_inactivity`. Re-enable with `gh workflow enable <workflow>`.
2. **Scheduled workflows in public repos are disabled after 60 days without repository activity.** Re-enable, and if the schedule matters, have it open an issue or ping when it fails so someone notices.
3. **Trigger didn't match**: the `on:` filters (`branches`, `paths`, `types`). Pull request `paths` filters compare against the merge base; a PR that only touches excluded paths starts nothing.
4. **Created by `GITHUB_TOKEN`**: pushes, PRs, and tags made by a workflow with the default token don't trigger other workflows. Use a GitHub App token (`access-and-secrets.md`).
5. **Fork PR awaiting approval**: first-time or outside contributors' runs wait for a maintainer to approve them (Settings → Actions → General → fork pull request workflows). Approve from the PR's Checks area after reading the diff, especially workflow changes.
6. **Workflow file invalid**: a YAML or expression error shows as a failed run with no jobs ("This run likely failed because of a workflow file issue"). `actionlint` locally.
7. **Actions disabled or policy-blocked**: the repo or org Actions permissions don't allow the action (`gh api repos/{owner}/{repo}/actions/permissions`).
8. **Skipped by `[skip ci]`** (or `[ci skip]`, `[no ci]`, `skip-checks: true`) in the head commit message for push and pull_request events.

## Required check stuck "Expected — waiting for status"

The ruleset requires a check name that no run reports: the job was renamed, moved, filtered out by `paths`, or skipped by `if:`. Fix the workflow (an always-running gate job, `github-actions-pro`'s `reliability.md`) or update the required check name. Don't remove the requirement to unblock one PR.
