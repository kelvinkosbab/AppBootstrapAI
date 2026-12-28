# Hardening Workflows

Work through these in order; the first three cover most real incidents. `zizmor` and `actionlint` find much of this mechanically, and `install.sh audit --topic github` flags the high-signal cases.

## 1. Token permissions

- Top level: `permissions: contents: read` (or `permissions: {}` for a workflow that needs nothing). Each job adds only what it uses:

  | Job does | Needs |
  | --- | --- |
  | Comments on a PR or adds labels | `pull-requests: write` (`issues: write` for issue comments) |
  | Publishes a release or pushes a tag | `contents: write` |
  | Uploads SARIF | `security-events: write` |
  | OIDC to a cloud provider | `id-token: write` |
  | Publishes to GitHub Packages | `packages: write` |
  | Pages deploy | `pages: write`, `id-token: write` |

- Set the repo (or org) default to read-only: Settings → Actions → General → Workflow permissions, or `gh api -X PUT repos/{owner}/{repo}/actions/permissions/workflow -f default_workflow_permissions=read -F can_approve_pull_request_reviews=false`.
- `actions/checkout` with `persist-credentials: false` unless a later step pushes; otherwise the token sits in `.git/config` for every later step, including third-party actions.

## 2. Pin actions and reusable workflows

- Every third-party `uses:` (steps and job-level reusable workflows) is pinned to a full 40-character commit SHA with the version in a comment. Tags and branches can be moved; the March 2025 `tj-actions/changed-files` compromise rewrote every tag to code that dumped secrets into logs.
- Resolve a tag to its commit:

  ```bash
  gh api repos/<owner>/<repo>/commits/<tag> --jq .sha
  ```

  Tools that pin a whole repo: `pinact`, `ratchet`, `zizmor --fix`. Check the SHA belongs to the action's own repo, not a fork network commit.
- `actions/*` and `github/*` are GitHub-owned; a major tag is acceptable, a SHA is safer.
- Docker actions: `docker://image@sha256:<digest>`, not a tag.
- Dependabot's `github-actions` ecosystem updates SHAs and their comments. Pins without Dependabot rot.
- Org or repo Actions policy can restrict which actions run and require SHA pinning (Settings → Actions → General → Actions permissions). Turn it on once the repo is pinned.

## 3. Script injection

Expressions are substituted into `run:` before the shell parses it. Attacker-controlled values include issue and PR titles and bodies, comment bodies, review bodies, commit messages, author names and emails, branch names (`github.head_ref`, `pull_request.head.ref`), labels, and `workflow_run.head_branch`.

```yaml
- env:
    TITLE: ${{ github.event.pull_request.title }}
    HEAD_REF: ${{ github.head_ref }}
  run: ./scripts/check-title.sh "$TITLE" "$HEAD_REF"
```

The same applies to `actions/github-script`'s `script:` (pass via `env:` and read `process.env`), to `with:` inputs that the action evaluates as code, and to values written to `$GITHUB_ENV` or `$GITHUB_OUTPUT` (a value with a newline can inject another variable; use the heredoc delimiter form with a random delimiter).

## 4. Privileged triggers

- `pull_request_target` and `workflow_run` run in the base repo with secrets and a write token. They must never check out or execute PR code: no `ref: ${{ github.event.pull_request.head.sha }}`, no `refs/pull/*`, no running scripts or build tools from an artifact a PR job produced.
- The safe split: build and test PR code under `pull_request` (no secrets for forks), upload results as an artifact, and let a `workflow_run` job read the artifact **as data** (validate it, never execute it) to comment or label.
- `issue_comment` triggers ("/deploy" chat-ops) run with secrets too; check `github.event.comment.author_association` and the PR's head SHA before acting.
- Label-gated runs (`if: contains(github.event.pull_request.labels.*.name, 'safe-to-test')`) are a review gate, not a sandbox: a push after the label still runs.

## 5. Secrets

- Reference secrets only in the step that uses them, via `env:`. Never `echo`, never in `with:` of an action you haven't read, never in artifact or cache paths.
- Structured secrets (JSON, PEM, base64 keystores) don't get masked line by line. Mask derived values with `echo "::add-mask::$VALUE"` before they could print.
- Fork PRs and Dependabot PRs get no repo secrets. Jobs that need one skip with `if: github.event.pull_request.head.repo.full_name == github.repository` rather than failing. Dependabot has its own secrets store if a private registry is needed.
- Release and store-upload jobs run in an `environment:` with required reviewers and environment-scoped secrets, so a workflow edit on a branch can't reach them.
- Prefer OIDC (`id-token: write`) to long-lived cloud keys; scope the cloud trust policy to the repo, branch, and environment claims.

## 6. Caches and artifacts

- A cache written by a PR is scoped to that PR's ref, but a cache written on `main` is read by everyone. Jobs that run untrusted code shouldn't save caches that `main` or release jobs restore; `cache-read-only` (setup-gradle) or `actions/cache/restore` on PRs keeps that line.
- Release jobs build from a clean checkout; don't restore a build-output cache into a signed artifact.
- Artifacts from PR runs are untrusted input to any later privileged job.

## 7. Runners

- Self-hosted runners never serve public repos (any fork PR runs code on the machine). For private repos, use ephemeral runners (`--ephemeral`), runner groups restricted to specific repos, and no persistent credentials on the host. `github-ci-ops-pro` covers operating them.

## Review checklist

- [ ] `permissions:` set at top level; jobs escalate individually
- [ ] Every third-party action and reusable workflow pinned to a SHA; Dependabot covers `github-actions`
- [ ] No `${{ github.event.* }}` or `github.head_ref` text inside `run:` or `script:`
- [ ] No privileged trigger checks out or executes PR code or PR artifacts
- [ ] Secrets scoped to steps; release secrets in protected environments
- [ ] `persist-credentials: false` where nothing pushes
- [ ] Repo default token is read-only and Actions can't approve PRs
