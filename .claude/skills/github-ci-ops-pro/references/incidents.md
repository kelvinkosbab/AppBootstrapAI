# Incidents

Move fast on containment, then be thorough on scope. Tell the user what you found at each step; rotating credentials and changing org settings are theirs to approve.

## A third-party action or dependency is compromised

Example: in March 2025 `tj-actions/changed-files` had every tag repointed to code that printed runner secrets into the job log, so any public repo using it by tag exposed its secrets in readable logs.

1. **Find every use**, including reusable workflows and composite actions:

   ```bash
   grep -rn "uses: *<owner>/<action>" .github/
   gh api -X GET search/code -f q='"<owner>/<action>" path:.github org:<org>'
   ```

2. **Stop new runs from using it**: replace it (or pin to a SHA from before the compromise, verified against the maintainer's advisory), or disable the affected workflows (`gh workflow disable <wf>`). An org Actions policy can block the action everywhere at once.
3. **Scope the exposure**: list runs that used the action during the compromise window (`gh run list --workflow <wf> --created '>=<date>'`). For each, which secrets and token permissions were in scope for that job?
4. **Read the logs of those runs** for leaked values (encoded blobs, unexpected output in the action's step). Public repo logs are readable by anyone.
5. **Rotate every secret that was in scope**, even if you can't prove it leaked, and revoke the old values at the provider (`access-and-secrets.md`). `GITHUB_TOKEN` expires at job end; App tokens within an hour; PATs and cloud keys don't.
6. **Delete the logs** of affected runs once you've reviewed them (`gh api -X DELETE repos/{owner}/{repo}/actions/runs/<id>/logs`), so leaked values stop being readable. Get a yes first: it removes evidence too.
7. **Harden**: SHA-pin all actions, Dependabot for `github-actions`, read-only default token, allowed-actions policy (`github-actions-pro`'s `hardening.md`).

## A secret leaked

Through a log, an artifact, a commit, or a screenshot:

1. **Revoke or rotate at the provider first.** Deleting the log or commit doesn't un-leak it; forks, caches, and clones may have it.
2. Set the new value (`gh secret set`) and confirm the workflow works.
3. Remove the exposure: delete the run's logs or the artifact; for a committed secret, rotate first, then clean history only if the user wants it (rewriting history is disruptive and needs their explicit go-ahead).
4. Check for use of the old credential at the provider (App Store Connect, Play Console, cloud audit logs).
5. Turn on secret scanning and push protection if they're off.

## A suspicious run or workflow change

- A PR that edits `.github/workflows/`, `.github/actions/`, build scripts, or Gradle/SPM plugins is a CI change; read it before approving a fork PR's workflow run.
- `pull_request_target` or `workflow_run` workflows that touch PR code are the usual path to secrets (`hardening.md`).
- The org audit log (`gh api orgs/{org}/audit-log -f phrase='action:workflows'` where available) shows workflow and settings changes.
- Cancel a running suspicious job (`gh run cancel <id>`), disable the workflow, then investigate.

## GitHub outage or degraded Actions

- Check githubstatus.com before debugging a wave of queued jobs, failed checkouts, or artifact upload errors.
- Don't change workflows to work around an outage. Re-run failed jobs once it's resolved (`gh run rerun <id> --failed`).
- Release deadlines: a documented manual release path (`beta-deployment-pro`) is the fallback, not a hastily edited workflow.

## After any incident

Write a short note: what happened, the window, what was exposed, what was rotated, and what changed to prevent a repeat. Put it where the team keeps incident notes, without secret values.
