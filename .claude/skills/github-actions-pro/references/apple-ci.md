# Apple CI on GitHub Actions

Xcode builds need macOS runners, which cost 10× Linux minutes on private repos and are slower to start. Run what you can on Linux, pin everything on macOS, and keep the evidence when a test fails.

## What runs where

| Work | Runner |
| --- | --- |
| `swift build` / `swift test` for packages and modules with no Apple-only frameworks | `ubuntu-24.04` with `container: swift:<version>` |
| SwiftLint, SwiftFormat / swift-format lint | Linux (`ghcr.io/realm/swiftlint` image or the binary) |
| Xcode builds, simulator tests, UI tests, `xcodebuild analyze`, archives | `macos-<n>` (pinned, never `macos-latest`) |
| DocC build for a package | Linux (`swift package generate-documentation`) unless it needs Apple SDKs |

A local SPM package (`apple-modular-architecture.md`) is the cheapest win: most modules test under `swift test` on Linux, and only the app shell and Apple-framework modules need macOS.

## Pin the toolchain

- **Runner image**: `runs-on: macos-15` (or the newer image your Xcode needs). `macos-latest` moves to a new image, and a new default Xcode, without a commit in your repo.
- **Xcode**: select it explicitly. Each image lists its installed Xcodes in the `actions/runner-images` README; check that before bumping.

  ```yaml
  - run: sudo xcode-select -s "/Applications/Xcode_${XCODE_VERSION}.app"
    env: { XCODE_VERSION: "26.2" }
  - run: xcodebuild -version
  ```

- **Simulator**: name a device and OS that exist on the image, or resolve one at run time. A missing destination fails with `Unable to find a destination matching…`.

  ```bash
  xcrun simctl list devices available | grep -m1 "iPhone"   # see what's there
  xcodebuild test -scheme App -destination "platform=iOS Simulator,name=iPhone 17,OS=latest"
  ```

- **Swift on Linux**: `container: swift:<version>` with the version matching the `swift-tools-version` you test against.

## Example: package on Linux, app on macOS

```yaml
name: Apple CI
on:
  pull_request:
    paths: ["apple/**", ".github/workflows/apple.yml"]
  push:
    branches: [main]
permissions:
  contents: read
concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
jobs:
  package:
    runs-on: ubuntu-24.04
    container: swift:6.2
    timeout-minutes: 20
    steps:
      - uses: actions/checkout@<sha> # v5
        with: { persist-credentials: false }
      - uses: actions/cache@<sha> # v5
        with:
          path: apple/MyAppPackages/.build
          key: spm-linux-${{ hashFiles('apple/MyAppPackages/Package.resolved') }}
      - run: swift test --package-path apple/MyAppPackages --parallel

  app:
    runs-on: macos-15
    timeout-minutes: 45
    steps:
      - uses: actions/checkout@<sha> # v5
        with: { persist-credentials: false }
      - run: sudo xcode-select -s /Applications/Xcode_26.2.app
      - uses: actions/cache@<sha> # v5
        with:
          path: ~/Library/Caches/org.swift.swiftpm
          key: spm-macos-${{ hashFiles('**/Package.resolved') }}
      - run: |
          set -euo pipefail
          xcodebuild test -project apple/MyApp.xcodeproj -scheme MyApp \
            -destination "platform=iOS Simulator,name=iPhone 17,OS=latest" \
            -resultBundlePath "$RUNNER_TEMP/MyApp.xcresult" \
            -skipPackagePluginValidation -skipMacroValidation | tee "$RUNNER_TEMP/xcodebuild.log"
      - if: failure()
        uses: actions/upload-artifact@<sha> # v6
        with:
          name: xcresult
          path: ${{ runner.temp }}/MyApp.xcresult
          retention-days: 7
```

Notes:

- `| tee` (or `| xcbeautify`) hides `xcodebuild`'s exit code unless `pipefail` is set. `set -o pipefail` is the one line that most often separates a real gate from a decorative one.
- `-skipPackagePluginValidation -skipMacroValidation` are needed in CI when packages use build-tool plugins or macros (there's no one to click "Trust").
- Don't cache `DerivedData` across Xcode versions; key it on the Xcode version if you cache it at all.
- Resolve packages once (`xcodebuild -resolvePackageDependencies`) and commit `Package.resolved` so CI builds what you tested.

## Tests and flakes

- Simulator boot is the usual infrastructure flake. Boot it before the build (`xcrun simctl boot "iPhone 17"`) so a boot failure is its own step, not a test failure.
- Parallel testing on CI: `-parallel-testing-enabled YES -maximum-parallel-testing-workers 2` on the standard runners; more workers than cores makes timing tests flaky.
- Repeated-failure detection (`-test-iterations`, `-run-tests-until-failure`) belongs in a scheduled or manual job, not every PR (`flaky-tests-pro`).
- UI tests are slow and the most expensive minutes you buy: run them nightly or on `main`, and keep a fast unit-test check as the required PR gate (`apple-testing-strategy.md`).

## Static checks

- `xcodebuild analyze` for C-family code (`apple-build-security.md`); pure Swift skips it.
- SwiftLint with `--strict` and a pinned version (`apple-linting-strategy.md`); the analyzer rules need the compiler log from a build.
- Library repos add `swift package diagnose-api-breaking-changes <last-tag>` on PRs (`swift-library-pro`).

## Signing and release

PR CI never needs signing: build for the simulator, or pass `CODE_SIGNING_ALLOWED=NO` for device builds you only compile. Archives, signing, and TestFlight upload live in a separate release workflow gated by an `environment:`; `beta-deployment-pro` covers that pipeline.
