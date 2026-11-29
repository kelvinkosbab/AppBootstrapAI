# Issues and Releases

## Writing an issue

Search first so you don't file a duplicate: `gh issue list --search "crash empty scan in:title,body" --state all`.

- **Title**: the symptom or the goal, specific enough to find later. `Scan list crashes when Bonjour returns no services`, not `Crash`.
- **Bug body**: steps to reproduce, expected vs actual, environment (app version and build, OS and device, platform), logs or a crash report trimmed to the relevant lines, and the first bad version if known. Strip tokens, emails, and device identifiers from logs.
- **Feature body**: the user problem, the proposed behavior, acceptance checks, and what's out of scope. For two-platform apps, say which platforms.
- Use the repo's issue form when it has one (`gh issue create --template "Bug report"`), its labels, and `--assignee @me` only when the user is taking it.

```bash
gh issue create --title "Scan list crashes when Bonjour returns no services" \
  --body-file "$TMPDIR/issue.md" --label bug
```

`gh issue develop <n> --checkout` creates a branch linked to the issue.

## Triage

For each new issue: confirm it's reproducible or ask for what's missing, de-duplicate (close as duplicate with a link), label type and area, and set priority the way the repo does. Close with a reason: `gh issue close <n> --reason "not planned" --comment "…"` or `--reason completed`. Never close or relabel issues in bulk without the user's go-ahead; it notifies every subscriber.

A useful starting label set (keep it small and consistent; release notes group by it):

| Label | Use |
| --- | --- |
| `bug`, `enhancement`, `documentation` | Type |
| `breaking-change` | Needs a major version (libraries) or migration notes |
| `dependencies` | Dependabot / Renovate PRs |
| `platform: apple`, `platform: android` | Two-platform repos |
| `good first issue`, `help wanted` | Open-source contributors |
| `skip-changelog` | Excluded from generated notes |

## Releases

Pick one tagging scheme and keep it: `v1.4.0` for apps and Android libraries; Swift packages resolve plain SemVer tags (`1.4.0`, with or without `v`; be consistent, because consumers pin them).

**Apps**: the GitHub release records what shipped. The store build number and version come from CI (`apple-testflight-deployment.md`, `android-play-beta-deployment.md`); tag the commit that produced the store build.

**Libraries**: the tag is the release. Decide the version from the API diff (`swift-library-pro`, `android-library-pro`), update `CHANGELOG.md`, merge, then tag from the merged commit.

```bash
git switch main && git pull --ff-only
git tag -a v1.4.0 -m "v1.4.0" && git push origin v1.4.0     # only when asked to push
gh release create v1.4.0 --verify-tag --generate-notes --title "v1.4.0"
gh release create v2.0.0-beta.1 --verify-tag --generate-notes --prerelease
```

- `--generate-notes` builds notes from merged PRs since the previous release (`--notes-start-tag` to choose the start). Grouping comes from `.github/release.yml`:

  ```yaml
  changelog:
    exclude:
      labels: [skip-changelog]
      authors: [dependabot]
    categories:
      - title: Breaking changes
        labels: [breaking-change]
      - title: New features
        labels: [enhancement]
      - title: Fixes
        labels: [bug]
      - title: Other changes
        labels: ["*"]
  ```

- When the repo keeps a `CHANGELOG.md` (Keep a Changelog, `project-documentation.md`), use its section as the notes instead: `--notes-file <(sed -n '/^## \[1.4.0\]/,/^## \[/p' CHANGELOG.md | sed '$d')`.
- Attach build products only when they're meant for download: XCFramework zips with their checksum, sample APKs. Never attach signing material or unsigned release binaries.
- Prefer releasing from CI on a tag push (`release.yml` workflow with `contents: write`) so the release is reproducible; publishing to Maven Central or the stores belongs in that workflow, not on a laptop.
- Publishing a release notifies watchers and is hard to take back. Create it only when asked; use `--draft` when the user wants to review the notes first.
