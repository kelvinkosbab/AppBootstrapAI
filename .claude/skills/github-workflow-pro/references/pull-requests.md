# Pull Requests

## Before opening

- **One change per PR.** A reviewer should understand it in one sitting: aim for under ~400 changed lines excluding generated files, lockfiles, and snapshots. Split refactors from behavior changes, and a mechanical rename from the feature that needed it.
- **Branch from the latest base**: `git fetch origin && git switch -c <branch> origin/main`. Name it the way the repo does (`git branch -r` shows the convention); otherwise `<type>/<short-topic>` such as `fix/empty-scan-crash`.
- **Run what CI runs** locally first: the build, tests, and linters from `CLAUDE.md` (`xcodebuild test`, `swift test`, `./gradlew test ktlintCheck detekt lintDebug`). Don't open a PR you know is red unless it's a draft that says so.
- **Check for an existing PR**: `gh pr list --head <branch> --state all`. If one is open, push to it and update its body. If one was closed or merged, open a new one.

## Title

- Imperative, ≤ 72 characters, no period: `Add offline mode to the scan list`.
- Follow the repo's convention when it has one: Conventional Commits (`fix(scan): handle empty results`), a ticket prefix (`[APP-142] …`), or a release-note-ready title when the repo squash-merges (the title becomes the commit subject on `main`).
- Never `Update files`, `WIP`, or a branch name.

## Body

Fill in the repo's template first. Without one, use:

```markdown
## Why
One or two sentences: the problem or goal, with a link to the issue.

## What changed
The decisions a reviewer needs, not a list of files. Call out anything surprising.

## How I tested
- `swift test --filter ScanListTests` (or the exact commands)
- iPhone 17 simulator, iOS 27; Pixel 9 emulator, API 36
- Screenshots / screen recording for UI changes (before and after)

## Risks and follow-ups
Migrations, feature flags, platform parity, anything deferred (link the issue).

Fixes #123
```

- **Linking**: `Fixes`, `Closes`, or `Resolves #123` closes the issue when the PR merges into the default branch; it does nothing for other bases. Use `Refs #123` for related issues that shouldn't close. Cross-repo: `Fixes owner/repo#123`.
- **UI changes** get screenshots or a recording; for both platforms, show both. For accessibility work, include the VoiceOver / TalkBack behavior.
- **Library changes** say whether the change is breaking and which version bump it needs (`swift-library-pro`, `android-library-pro`), and add the CHANGELOG entry in the same PR when the repo keeps one.
- **Cross-platform repos**: say whether the other platform is done in this PR, a follow-up (link it), or not applicable (`cross-platform-development.md`).
- Leave out test counts, file inventories, and process narration ("ran the tests, all green"); the checks show that.

Write the body to a file and pass `--body-file` so quoting and backticks survive the shell.

## Create

```bash
gh pr create --draft --base main --head fix/empty-scan-crash \
  --title "Fix crash when scan results are empty" \
  --body-file "$TMPDIR/pr-body.md" \
  --assignee @me --label bug
```

- **Draft or ready**: draft by default when an agent opens it, so the user sees it before reviewers are notified. Open ready only when the user asked for review now. `gh pr ready <n>` flips it later.
- **Assignee**: the person who asked for the work and will drive it to merge. `@me` resolves to the authenticated account; under a bot or GitHub App identity, use the requester's login. Assign separately with `gh pr edit <n> --add-assignee <login>` if the create call can't.
- **Reviewers**: CODEOWNERS requests owners automatically. Add others with `gh pr edit <n> --add-reviewer alice,org/team` only when the user names them or the repo's contributing guide says who reviews. Requesting yourself fails because authors can't review their own PRs.
- **Labels**: only labels that exist (`gh label list`); don't invent new ones in a PR. Use the ones release notes group by (`.github/release.yml`), such as `bug`, `enhancement`, `breaking-change`, `dependencies`.
- **Milestone / project**: `--milestone`, `--project` only when the repo uses them and the user asked.
- **Forks**: when the agent can't push to the upstream repo, push to the fork and pass `--repo upstream/repo --head fork-owner:branch`.

## Update

- Push new commits; don't force-push a branch under review unless the user asks (it breaks reviewers' "changes since last review" view). If you must rebase, use `git push --force-with-lease`, never `--force`.
- Keep the body true: edit it when scope changes (`gh pr edit <n> --body-file …`). Reviewers read the body, not the commit list.
- Re-request review after addressing feedback: `gh pr edit <n> --add-reviewer <login>`.
- Base moved and the PR is behind: merge the base into the branch (`git merge origin/main`), or `gh pr update-branch <n>`, rather than rebasing a reviewed branch.

## Stacked PRs

When a large change must land in pieces, open each PR against the previous one's branch, say "Stacked on #41" at the top of the body, and keep each reviewable alone. After the bottom one merges, retarget the next (`gh pr edit <n> --base main`). Don't put `Fixes #` on a stacked PR whose base isn't the default branch; it won't close anything.

## Merge (only when asked)

- Use the strategy the repo allows and uses (`gh repo view --json squashMergeAllowed,mergeCommitAllowed,rebaseMergeAllowed`). Squash is the common default for app repos: the PR title becomes the commit subject, so it must read well in `git log`.
- `gh pr merge <n> --squash --delete-branch`, or `--auto` to merge once required checks and reviews pass. Auto-merge is a merge: it needs the same request.
- Never use `--admin` to bypass branch protection.
