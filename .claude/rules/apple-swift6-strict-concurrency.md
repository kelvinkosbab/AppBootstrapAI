---
description: Enforce Swift 6 strict concurrency (6.2+ isolation defaults) when writing or reviewing Swift code
globs: "**/*.swift"
paths:
  - "**/*.swift"
must:
  - "Never use `@unchecked Sendable`; use an actor, a `Sendable` value type, or `Mutex` instead."
  - "With `NonisolatedNonsendingByDefault`, a `nonisolated async` function runs on the caller's actor; mark CPU or blocking work `@concurrent`."
  - "Put `@MainActor` on the type, and only where the module's default isolation isn't already MainActor."
  - "Re-check actor state after every `await`; no `DispatchQueue.main.async`, `Task.detached`, or global mutable `static var`."
---

# Swift 6 Strict Concurrency

Projects build in the `.v6` language mode (`SWIFT_STRICT_CONCURRENCY = complete`), so data-race diagnostics are errors. "Swift 6.4" is the toolchain; the language mode stays `.v6`. Deep review and examples: `swift-concurrency-pro` (`references/new-features.md` for the 6.2 isolation changes, `actors.md` for reentrancy).

## Know the module's isolation settings first

The bundle's app packages (`scaffold-spm-package.sh`, `Package.template.swift`) turn on two upcoming features, and UI / feature modules add `.defaultIsolation(MainActor.self)`. Check the target's settings before you add or remove an annotation:

- **`NonisolatedNonsendingByDefault` (SE-0461)**: a `nonisolated async` function runs on the **caller's** actor. Calling it from the main actor does not move the work off it. Mark CPU-heavy or blocking work `@concurrent`, and never write a `nonisolated async` function expecting it to run in the background.
- **`.defaultIsolation(MainActor.self)`**: every declaration is `@MainActor` unless marked otherwise. Don't add a redundant `@MainActor`; mark types that must not be on the main actor `nonisolated` (parsers, value types used off-main).
- **`InferIsolatedConformances` (SE-0470)**: a main-actor type's conformance is main-actor isolated. Write `nonisolated` on the conformance only when other isolation domains call it.
- Core, data, and published-library modules stay nonisolated by default; their types are `Sendable` values, actors, or nonisolated.

## Pick the right home for state

- **UI state and view models**: `@MainActor @Observable final class` (see `apple-swiftui-mvvm.md`), with `@MainActor` on the type, not on members.
- **Shared mutable state used off the main actor** (caches, sessions, I/O coordinators): an `actor`. Don't put networking, parsing, or disk work on a `@MainActor` class just to satisfy the compiler.
- **Small synchronous state guarded by a lock**: `Mutex` from `Synchronization` in a `final class`, which is `Sendable` without `@unchecked`.
- **Values crossing isolation boundaries**: `Sendable` structs and enums. Use `sending` parameters or results to pass a non-`Sendable` value you hand off for good.
- **Never `@unchecked Sendable`.** `nonisolated(unsafe)` only on a `let` the compiler can't prove safe, with a comment saying why.
- **No global mutable `static var`**: a `static let` of a `Sendable` type, an actor, or an injected dependency.

## Structured over unstructured

- **`async let` or a task group** for parallel child work; never `Task {}` in a loop.
- **`Task {}`** only to bridge from synchronous code (a button action, a delegate callback); store and cancel it if it can outlive its caller. **No `Task.detached`** unless you need to shed the caller's isolation and priority, and say why.
- **No `DispatchQueue.main.async`**, `DispatchSemaphore` waits on async work, or `MainActor.assumeIsolated` unless isolation is guaranteed (and documented) at that call site.
- **Cancellation is cooperative**: check `Task.isCancelled` or call `try Task.checkCancellation()` in loops; never swallow `CancellationError`.

## Actor reentrancy

- An actor can run other calls while one is suspended at an `await`. **Re-validate any state you read before the `await`** after it resumes; don't check-then-await-then-act.
- Coalesce duplicate in-flight work by storing a `Task` in the actor (for example, one download per URL) instead of a boolean flag.

## Interop

- **Objective-C delegate protocols** (`URLSessionDelegate`, `CLLocationManagerDelegate`): `@preconcurrency` on the conformance, not `nonisolated` methods. When both sides are `@MainActor`, call through directly with no `Task` hop.
- **Completion-handler APIs**: wrap with `withCheckedThrowingContinuation`, resuming exactly once on every path.
- **SwiftUI environment values**: declare with `@Entry`, not a hand-written `EnvironmentKey`.
- **Inside a `View`**, don't wrap `@State` changes in `Task { @MainActor in }`; the body is already main-actor.
- Retain cycles from `Task` and closure captures are covered by `apple-memory-management.md`.
