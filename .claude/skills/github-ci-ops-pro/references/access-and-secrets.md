# Secrets, Variables, Environments, and Settings

## Where a value belongs

| Value | Store | Scope |
| --- | --- | --- |
| Credentials, keys, tokens, keystores, `.p8` / `.p12`, service-account JSON | **Secret** | Environment for release credentials; repo for CI-only ones; org for shared ones, limited to selected repos |
| Non-sensitive config (Xcode version, bundle id, app id of a GitHub App, simulator name) | **Variable** (`vars.NAME`) | Same scopes as secrets; readable in logs |
| Store and deploy credentials | **Environment secret** in a protected environment | Only jobs that declare `environment: <name>` and pass its protection rules |
| Private registry credentials Dependabot needs | **Dependabot secret** | Dependabot runs can't read Actions secrets |

Precedence: environment overrides repo, repo overrides org.

## Managing them

```bash
gh secret list                                   # names and update dates only
gh secret list --env production
gh secret set APP_STORE_CONNECT_KEY_P8 < AuthKey.p8          # from a file the user has
gh secret set PLAY_SERVICE_ACCOUNT_JSON --env production < sa.json
gh secret set NAME                                # prompts; the user types it
gh secret delete NAME
gh variable set XCODE_VERSION --body "26.2"
gh variable list
gh secret set NAME --app dependabot               # Dependabot secrets
```

- The agent never sees or prints secret values. When a secret has to be created, give the user the exact `gh secret set` command (or the Settings path) and let them run it.
- Binary material (keystores, `.p12`) goes in base64 (`base64 -i release.jks | gh secret set ANDROID_KEYSTORE_B64`), decoded to `$RUNNER_TEMP` in the job and removed in an `always()` step.
- Secrets are capped at 48 KB each; larger files go encrypted in the repo with the passphrase as a secret, or in a secret store fetched via OIDC.

## Environments

```bash
gh api -X PUT repos/{owner}/{repo}/environments/production \
  --input - <<'JSON'
{ "wait_timer": 0,
  "reviewers": [{ "type": "User", "id": <user-id> }],
  "deployment_branch_policy": { "protected_branches": false, "custom_branch_policies": true } }
JSON
gh api -X POST repos/{owner}/{repo}/environments/production/deployment-branch-policies \
  -f name='v*' -f type=tag
```

- Release workflows declare `environment: production` (or `testflight`, `play-internal`). Required reviewers approve each deployment; branch and tag policies stop a feature branch from using the credentials.
- Reviewer approval happens in the run's UI; never approve a deployment on the user's behalf.

## Rotation

Rotate on a schedule (yearly at least) and immediately when a person with access leaves or a secret may have leaked (`incidents.md`):

1. Create the new credential at the provider (App Store Connect API key, Play service account key, cloud key).
2. User sets the new value: `gh secret set NAME`.
3. Run the workflow that uses it (dispatch a dry run) and confirm it works.
4. Revoke the old credential at the provider. Updating the secret doesn't revoke anything.
5. Record the rotation date (the secret's `updated_at` in `gh secret list` helps).

## Bot identity: GitHub App tokens

Use a GitHub App, not `GITHUB_TOKEN` or a personal PAT, when a workflow must:

- open a PR or push a commit that should **trigger CI** (events from `GITHUB_TOKEN` don't start workflows),
- push to a protected branch through a ruleset bypass,
- act on another repo.

Set up once: create an App owned by the org or user with only the permissions needed (for example Contents: write, Pull requests: write), install it on the specific repos, store the App ID as a variable and the private key as a secret, and mint a short-lived token per job with `actions/create-github-app-token`. Fine-grained PATs work but belong to a person and expire.

## Actions settings worth checking

```bash
gh api repos/{owner}/{repo}/actions/permissions                 # enabled, allowed_actions
gh api repos/{owner}/{repo}/actions/permissions/workflow        # default token scope
gh api repos/{owner}/{repo}/actions/permissions/selected-actions
gh api repos/{owner}/{repo}/actions/permissions/fork-pr-contributor-approval
```

Recommended, and change only with the user's go-ahead:

- **Default workflow token: read** (`default_workflow_permissions=read`), and **Actions can't create or approve PRs** unless a workflow needs it.
- **Allowed actions**: GitHub-owned, verified creators, and an explicit allowlist, with SHA pinning required once the repo is pinned.
- **Fork PR approval**: require approval for first-time contributors (or all outside collaborators) on public repos.
- **Private repos**: don't send secrets or write tokens to fork PR workflows.
- **Artifact and log retention**: lower than the 90-day default for most app repos.
