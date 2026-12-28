# Runners

## GitHub-hosted

- **Standard runners**: `ubuntu-24.04`, `ubuntu-24.04-arm`, `windows-*`, `macos-<n>` (Apple silicon). Images update weekly; each image's README in `actions/runner-images` lists installed Xcodes, simulators, SDKs, and JDKs.
- **Larger runners**: more cores and memory, static IPs, and GPU options, billed per minute on every plan. macOS larger runners use `-xlarge` labels (for example `macos-15-xlarge`). Worth it when a job is CPU-bound and people wait on it.
- **Image lifecycle**: new images arrive in beta, become GA, then `-latest` moves to them; old images get a published deprecation and retirement date, with brownouts before removal. Subscribe to the `actions/runner-images` announcements and track the macOS dates against your Xcode plan.
- **Pin images** in workflows (`macos-15`, `ubuntu-24.04`) and move deliberately in one PR that also bumps the Xcode or JDK selection.

When a job fails right after an image update (tool missing, new default version), compare the image versions in the "Set up job" step of a passing and a failing run.

## Self-hosted

Use them when you need hardware or software GitHub doesn't host (specific Xcode betas on your own Macs, real devices, GPUs) or when the minutes math favors owned Macs.

Rules:

- **Never on public repos.** Any fork PR can run arbitrary code on the machine.
- **Ephemeral where possible**: register with `--ephemeral` so each runner takes one job and is torn down (VMs via Tart, Anka, or similar for macOS). A persistent runner keeps whatever the last job left behind, including credentials and poisoned caches.
- **Runner groups** restricted to the repos (and workflows) that need them; labels for capabilities (`self-hosted`, `macOS`, `xcode-27`, `device-farm`).
- **No long-lived credentials on the host.** Jobs get secrets from Actions; the machine doesn't keep a signing keychain unlocked between jobs.
- **Keep the runner application current**: GitHub stops accepting outdated runner versions, and JavaScript actions now need Node 24 support (runner 2.327.1+; macOS 13.4 and earlier can't run it).
- **Monitor**: offline runners make jobs queue silently.

```bash
gh api repos/{owner}/{repo}/actions/runners --jq '.runners[] | [.name, .status, .busy, ([.labels[].name] | join(","))] | @tsv'
gh api -X POST repos/{owner}/{repo}/actions/runners/registration-token --jq .token   # hand to the user; short-lived
gh api -X DELETE repos/{owner}/{repo}/actions/runners/<runner-id>                    # confirm first
```

Org-level runners and groups use the same endpoints under `orgs/{org}/actions/`.

## Choosing

| Need | Choice |
| --- | --- |
| Android, Kotlin, lint, SPM package tests | Standard Linux |
| Xcode builds and simulator tests | Standard macOS, pinned image |
| Faster macOS for long builds | macOS larger runner |
| Xcode version not on any hosted image, real iOS devices | Self-hosted Mac, ephemeral VMs |
| Heavy Gradle builds blocking PRs | Larger Linux runner, or Gradle build cache + configuration cache first |
