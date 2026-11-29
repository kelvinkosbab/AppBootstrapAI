# Repo Setup and Audit

Run this when a repo is new to collaborators or an audit flags missing pieces. Each file below is a small, reviewable change; propose them in one PR titled like `Add PR template, CODEOWNERS, and Dependabot`.

## Pull request template

`.github/pull_request_template.md`, short enough that people fill it in:

```markdown
## Why
<!-- The problem or goal. Link the issue: Fixes #123 -->

## What changed
<!-- Decisions a reviewer needs; not a file list. -->

## How I tested
<!-- Commands, devices / simulators, screenshots or recordings for UI. -->

## Checklist
- [ ] Tests added or updated
- [ ] Accessibility checked (VoiceOver / TalkBack) for UI changes
- [ ] Strings localized; no hardcoded user-facing text
- [ ] CHANGELOG updated (libraries) / release notes label set
```

Add the platform-parity checkbox for two-platform repos (`cross-platform-development.md`) and a "breaking change?" line for libraries. Multiple templates go in `.github/PULL_REQUEST_TEMPLATE/` but are only offered through a `?template=` URL, so one default file is usually better.

## Issue forms

`.github/ISSUE_TEMPLATE/bug.yml` (forms validate required fields, unlike Markdown templates):

```yaml
name: Bug report
description: Something doesn't work
labels: [bug]
body:
  - type: textarea
    id: steps
    attributes: { label: Steps to reproduce }
    validations: { required: true }
  - type: textarea
    id: expected
    attributes: { label: Expected vs actual }
    validations: { required: true }
  - type: input
    id: version
    attributes: { label: App version and build }
  - type: dropdown
    id: platform
    attributes:
      label: Platform
      options: [iOS, iPadOS, macOS, watchOS, tvOS, visionOS, Android]
  - type: textarea
    id: logs
    attributes: { label: Logs, render: shell, description: Remove tokens and personal data. }
```

Plus `feature.yml`, and `config.yml` with `blank_issues_enabled: false` and `contact_links` for support or security reports.

## CODEOWNERS

`.github/CODEOWNERS` (also read from the root or `docs/`). The last matching pattern wins, so put the catch-all first:

```text
*                         @org/app-team
/apple/                   @org/ios
/android/                 @org/android
/shared/                  @org/ios @org/android
/.github/workflows/       @org/release-owners
*.xcstrings               @org/localization
```

Owners must have write access or GitHub ignores the line. A solo repo can skip CODEOWNERS; it adds nothing when the only owner is the author.

## Branch protection and rulesets

Protect the default branch with a ruleset (Settings → Rules, or `gh api repos/{owner}/{repo}/rulesets`): require a PR, at least one approval for team repos, required status checks (build, tests, lint), up-to-date branches or a merge queue, no force pushes or deletions. Require CODEOWNERS review for paths that need it. With path-filtered workflows, a required check that never runs stays pending; add an always-running gate job (`cross-platform-parity-pro` repo setup covers this). Changing protection is a settings change on a shared repo: propose it to the user, don't apply it unasked.

## Dependency updates

`.github/dependabot.yml` covering every ecosystem in the repo, grouped so updates arrive as a few PRs rather than dozens:

```yaml
version: 2
updates:
  - package-ecosystem: github-actions
    directory: /
    schedule: { interval: weekly }
    groups: { actions: { patterns: ["*"] } }
  - package-ecosystem: swift          # Package.swift / Package.resolved
    directory: /
    schedule: { interval: weekly }
  - package-ecosystem: gradle         # build files and gradle/libs.versions.toml
    directory: /
    schedule: { interval: weekly }
    groups:
      androidx: { patterns: ["androidx.*"] }
      kotlin: { patterns: ["org.jetbrains.kotlin*", "com.google.devtools.ksp"] }
  - package-ecosystem: bundler        # fastlane Gemfile
    directory: /
    schedule: { interval: monthly }
```

Set `directory` to where the manifest lives (`/apple/MyAppPackages`, `/android`). Renovate (`renovate.json`) is an alternative with finer grouping and automerge rules; use one tool, not both. Group AGP, Kotlin, KSP, and the Compose compiler together; they move in lockstep (`android-gradle-conventions.md`). Dependabot PRs get no repository secrets, so jobs that need signing must skip them cleanly.

## Security settings

- **Secret scanning and push protection** on (free for public repos; GitHub Advanced Security for private ones).
- **Dependabot alerts and security updates** on.
- **Code scanning**: CodeQL supports Swift (needs a macOS runner) and Kotlin/Java; or run your existing linters' SARIF output. Start with the default setup, not a hand-written workflow.
- **`SECURITY.md`** with how to report a vulnerability privately (enable private vulnerability reporting for public repos).
- **Workflow token** default set to read-only (Settings → Actions → General), with workflows asking for more per job (`github-actions.md`).

## Labels

Create a consistent set once (`issues-and-releases.md` lists a starting set):

```bash
gh label create "breaking-change" --color B60205 --description "Needs a major version or migration notes" --force
gh label clone owner/template-repo        # copy another repo's labels
```

Then `.github/release.yml` groups generated release notes by those labels.

## Audit checklist

1. Default branch protected (PR required, required checks, no force push).
2. PR template and issue forms exist and match how the team works.
3. CODEOWNERS for team repos, with owners who have write access.
4. Dependabot or Renovate covers every ecosystem, including `github-actions`.
5. Workflows follow `github-actions.md`: least-privilege `permissions:`, third-party actions pinned to SHAs, no untrusted input in `run:`, timeouts and concurrency.
6. Secret scanning, push protection, and Dependabot alerts on; `SECURITY.md` present for public repos.
7. Labels exist for every category `.github/release.yml` groups by.

`install.sh audit --topic github` checks the file-level items (2–5) automatically; settings (1, 6) need `gh api` or the user.
