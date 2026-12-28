---
description: Logging strategy for Apple platforms — os.Logger / OSLog over print/NSLog, subsystem/category conventions, privacy markers, log-level discipline, signposts, what never to log
globs: "**/*.swift"
paths:
  - "**/*.swift"
must:
  - "Log with `Logger`, never `print` or `NSLog`, in shipping code."
  - "Use the bundle ID as subsystem and one category per area, held in a `static let`."
  - "Mark values `.public` only when non-sensitive; never log secrets, tokens, or PII."
  - "Match the level to severity; reserve `.error` and `.fault` for real problems."
---

# Apple Logging Strategy

Shipping code logs through the unified logging system (`os.Logger`). This is the checklist; examples, the level table, signposts, and how to read logs back are in [`swift-logging-pro/references/logging-strategy.md`](../skills/swift-logging-pro/references/logging-strategy.md). Review with `swift-logging-pro`.

## Use `Logger`

- **`Logger`, never `print`, `debugPrint`, or `NSLog`** in shipping code. `print` is fine in tests, scripts, plugins, and CLIs.
- **One subsystem** (the bundle identifier) defined once; **one category per area** (`Networking`, `Auth`, `Sync`).
- **Hold loggers as `static let`** in a `Logger` extension (`Logger.networking`), not built per call.

## Privacy

- Interpolated values are **`<private>` by default**; static text is public.
- **Mark `.public`** only non-sensitive values you need to read: counts, status codes, durations, enum cases.
- **`.private(mask: .hash)`** for identifiers you need to correlate but not read.
- **Never log** secrets or tokens (not even `.private`), PII beyond a hashed correlation ID, or whole request and response bodies.

## Levels

- `.debug` for developer detail (not stored unless enabled), `.info` for helpful context, `.notice` (the default) for state changes worth keeping, `.error` for recoverable failures, `.fault` for bugs that should never happen.
- **Match the level to severity**; a routine `.fault` teaches people to ignore faults. Per-iteration detail in loops is `.debug`.

## Performance

- **Interpolate directly in the call**; arguments are evaluated lazily, so no manual level guards and no pre-built strings.
- **Time intervals with `OSSignposter`**, not log lines with timestamps.
- **Read logs** with Console, `log stream` / `log show`, or `OSLogStore` in-app for bug reports; don't build a custom file logger.
