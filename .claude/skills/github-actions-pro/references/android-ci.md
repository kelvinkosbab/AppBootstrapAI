# Android CI on GitHub Actions

Everything Android runs on Linux, including emulators (with KVM). The work is keeping Gradle fast and the emulator reliable.

## Baseline job

```yaml
jobs:
  check:
    runs-on: ubuntu-24.04
    timeout-minutes: 30
    steps:
      - uses: actions/checkout@<sha> # v5
        with: { persist-credentials: false }
      - uses: actions/setup-java@<sha> # v5
        with: { distribution: temurin, java-version: 17 }
      - uses: gradle/actions/setup-gradle@<sha> # v5
      - run: ./gradlew ktlintCheck detekt lintDebug testDebugUnitTest --continue
      - if: failure()
        uses: actions/upload-artifact@<sha> # v6
        with:
          name: reports
          path: "**/build/reports/"
          retention-days: 7
```

- **JDK**: pin the version AGP requires (`android-gradle-conventions.md`); `temurin` is the usual distribution.
- **`setup-gradle`** caches dependencies and the configuration cache and validates the wrapper JAR. By default only the default branch writes the cache, so PR branches don't evict it (the repo cache limit is 10 GB unless raised); keep that default.
- **`--continue`** runs every check and reports all failures; the step still fails.
- **One Gradle invocation per job** reuses the daemon and configuration cache. Several `./gradlew` steps in one job are fine; several jobs each doing a cold configuration cost minutes.
- Don't set `org.gradle.jvmargs` lower than the build needs to "fit" the runner; standard Linux runners have 16 GB for public repos and less for private ones, so check `free -h` when the daemon dies.

## Emulator tests

```yaml
  instrumented:
    runs-on: ubuntu-24.04
    timeout-minutes: 45
    steps:
      - uses: actions/checkout@<sha> # v5
      - name: Enable KVM
        run: |
          echo 'KERNEL=="kvm", GROUP="kvm", MODE="0666", OPTIONS+="static_node=kvm"' | sudo tee /etc/udev/rules.d/99-kvm4all.rules
          sudo udevadm control --reload-rules && sudo udevadm trigger --name-match=kvm
      - uses: actions/setup-java@<sha> # v5
        with: { distribution: temurin, java-version: 17 }
      - uses: gradle/actions/setup-gradle@<sha> # v5
      - uses: reactivecircus/android-emulator-runner@<sha> # v2
        with:
          api-level: 34
          arch: x86_64
          disable-animations: true
          script: ./gradlew connectedDebugAndroidTest
```

- Prefer **Gradle Managed Devices** (`./gradlew pixel6Api34DebugAndroidTest`) when the project defines them: the device is declared in the build, so local and CI match.
- Cache the AVD snapshot (the emulator runner's README shows the pattern) to cut boot time.
- Emulator suites are the slowest, flakiest gate; keep the required PR check to unit tests plus a small smoke set, and run the full suite on `main` or nightly (`flaky-tests-pro`).
- Firebase Test Lab or another device farm goes in a separate job that's skipped for fork PRs (it needs a secret).

## Static checks and gates

- ktlint, detekt, and Android Lint are three different checks (`android-linting-strategy.md`). Run all three; upload Lint and detekt SARIF to code scanning (`github/codeql-action/upload-sarif`, `security-events: write` on that job only) when the repo uses code scanning.
- **Baselines are not regenerated in CI.** A job that writes a new `lint-baseline.xml` or detekt baseline and passes has disabled the gate.
- JaCoCo coverage gates fail the build (`android-testing-strategy.md`); write the number to `$GITHUB_STEP_SUMMARY`.
- Library modules add the ABI check (`apiCheck` / `checkKotlinAbi`) on PRs (`android-library-pro`).

## Dependency and wrapper safety

- `gradle/actions/wrapper-validation` (or `setup-gradle`, which runs it) rejects a tampered `gradle-wrapper.jar` in a PR.
- Dependabot's `gradle` ecosystem reads the version catalog; group AndroidX and Kotlin updates so AGP, Kotlin, and the Compose compiler move together.
- Dependency verification (`gradle/verification-metadata.xml`) is worth it for libraries; failures after a dependency bump are expected and need the metadata regenerated in the same PR.

## Release

Release builds (`bundleRelease`), signing, and Play upload live in a separate workflow behind an `environment:` with the keystore decoded to `$RUNNER_TEMP` and removed in an `always()` step. `beta-deployment-pro` covers that pipeline; `r8-shrink-pro` covers mapping files.
