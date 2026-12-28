# Cost and Speed

## Where the minutes go

On private repos, GitHub-hosted minutes are billed with multipliers by runner OS: macOS costs roughly 10× Linux, so one 30-minute Xcode job costs about as much as five hours of Linux. Public repos get standard hosted runners free; larger runners are billed everywhere. Check the current rates on GitHub's billing docs before quoting numbers.

Measure before optimizing:

```bash
# Job durations for recent runs of one workflow
for id in $(gh run list --workflow ci.yml --limit 20 --json databaseId --jq '.[].databaseId'); do
  gh run view "$id" --json jobs \
    --jq '.jobs[] | select(.completedAt != null) | [.name, ((.completedAt|fromdate) - (.startedAt|fromdate))] | @tsv'
done | sort | awk -F'\t' '{s[$1]+=$2; n[$1]++} END {for (j in s) printf "%-40s %6.1f min avg\n", j, s[j]/n[j]/60}'
```

Billing and usage for the account or org: Settings → Billing → Usage (filter by repo and runner SKU), or the enhanced billing usage REST API (`gh api /organizations/{org}/settings/billing/usage` for orgs, `gh api /users/{user}/settings/billing/usage` for personal accounts) where enabled.

## Biggest levers, in order

1. **Move Linux-capable work off macOS**: SPM package tests in a `swift:` container, SwiftLint, Kotlin and Android entirely (`github-actions-pro`'s `apple-ci.md`).
2. **Don't run what didn't change**: path filters per platform (`apple/**`, `android/**`, `shared/**` runs both) with an always-running gate job as the required check.
3. **Cancel superseded runs**: `concurrency` with `cancel-in-progress` on PR workflows.
4. **Cache dependencies well** (below).
5. **Move slow suites off the PR path**: UI tests, emulator suites, and full matrices nightly or on `main`, with a fast required PR check.
6. **Right-size runners**: a larger runner that halves a job's time can cost the same and saves people waiting; arm64 Linux runners (`ubuntu-24.04-arm`) are cheaper per minute for workloads that support them.
7. **Shorter retention**: artifacts and logs default to 90 days; `retention-days: 7` on test reports, and a lower repo default (Settings → Actions → General → Artifact and log retention).

## Caches

```bash
gh cache list --limit 50 --sort last_accessed_at --json key,ref,sizeInBytes,lastAccessedAt
gh api repos/{owner}/{repo}/actions/cache/usage
gh cache delete <key-or-id>
gh cache delete --all            # confirm with the user first
```

- A repo's caches are capped (10 GB by default); past the cap, least-recently-used entries are evicted, and unused entries expire after 7 days. Thrashing shows as `Cache not found` on keys that were saved yesterday.
- **Scope**: a run can restore caches from its own ref and from the default branch. PR caches don't help other PRs, so let only `main` write the shared cache (setup-gradle does by default; use `actions/cache/restore` on PRs and `actions/cache/save` on `main` for SPM).
- **Keys**: hash the lockfile (`Package.resolved`, `gradle/libs.versions.toml` + wrapper properties) and include the OS and toolchain version. A key that changes every run (a timestamp, `github.sha`) saves a new entry every time and evicts useful ones.
- **What to cache**: downloaded dependencies (SPM checkouts, Gradle caches), not build outputs from a different toolchain (DerivedData across Xcode versions).
- Check hit rates in the cache step's log ("Cache restored from key" vs "Cache not found"). A cache that never hits is pure upload cost.

## Artifacts

```bash
gh api "repos/{owner}/{repo}/actions/artifacts?per_page=100" \
  --jq '.artifacts[] | [.name, .size_in_bytes, .created_at, .expired] | @tsv'
gh api -X DELETE repos/{owner}/{repo}/actions/artifacts/<artifact-id>
```

Upload on failure (`if: failure()`) for debugging evidence, always for release outputs. Compress `.xcresult` bundles (`zip -rq`) before upload; they're large and many small files upload slowly.

## Queue time

Jobs waiting to start usually mean concurrency limits (per plan, lower for macOS), a busy self-hosted pool, or a `concurrency` group serializing runs. `gh api repos/{owner}/{repo}/actions/runs/<id>/jobs --jq '.jobs[] | [.name, .created_at, .started_at] | @tsv'` shows when each job was queued and when it started; long gaps on macOS jobs point to the macOS concurrency limit.
