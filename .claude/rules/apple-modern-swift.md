---
description: Use current Swift and SwiftUI API instead of the deprecated patterns common in training data, and handle errors without crashing or swallowing them
globs: "**/*.swift"
paths:
  - "**/*.swift"
must:
  - "New observable state uses `@Observable`, never `ObservableObject` / `@Published`; navigation uses `NavigationStack`, never `NavigationView`."
  - "Use `foregroundStyle`, `.task`, two-parameter `onChange`, and `FormatStyle`; soft-deprecated API builds without warnings, so don't trust a clean build."
  - "No `try!` or force unwrap outside tests; no `try?` that discards an error the user or caller needs."
---

# Modern Swift and SwiftUI API

Much of the Swift in training data predates current SDKs, and many old SwiftUI APIs are soft-deprecated (no warning). Write the right-hand form in new code, and convert the left-hand form in code you are already changing. The full list is in `swiftui-pro` (`references/api.md`, `references/swift.md`); error-type design is in `swift-error-handling-pro`.

## SwiftUI

| Don't write | Write |
|---|---|
| `ObservableObject`, `@Published`, `@StateObject`, `@ObservedObject`, `@EnvironmentObject` | `@Observable` class; `@State` to own, plain property or `@Bindable` to pass, `@Environment(Type.self)` to inject |
| `NavigationView`, `NavigationLink(destination:)` in lists | `NavigationStack` / `NavigationSplitView`, `navigationDestination(for:)` |
| `.foregroundColor`, `.accentColor`, `.cornerRadius` | `.foregroundStyle`, `.tint`, `.clipShape(.rect(cornerRadius:))` |
| `.onAppear { Task { … } }` | `.task { … }` (or `.task(id:)`), cancelled when the view goes away |
| one-parameter `.onChange(of:) { value in }` | `.onChange(of:) { old, new in }` or no parameters |
| `.tabItem` | `Tab` |
| `.navigationBarLeading` / `.navigationBarTrailing` | `.cancellationAction`, `.confirmationAction`, `.primaryAction`, or `.topBarLeading` / `.topBarTrailing` |
| hand-written `EnvironmentKey` | `@Entry` |
| `AnyView`, `GeometryReader` for layout | `@ViewBuilder` / `some View`; `containerRelativeFrame`, `Layout`, `onGeometryChange` |
| `Text("a: " + value)` | `Text("a: \(value)")`, which stays localizable |

## Swift and Foundation

| Don't write | Write |
|---|---|
| `DateFormatter`, `NumberFormatter`, `String(format: "%.2f")` for display | `FormatStyle`: `value.formatted(.number.precision(.fractionLength(2)))`, `date.formatted(.dateTime…)` |
| `FileManager.default.urls(for: .documentDirectory…)` | `URL.documentsDirectory`, `.cachesDirectory`, `appending(path:)` |
| `replacingOccurrences(of:with:)` | `replacing(_:with:)` |
| `filter { … }.count` | `count(where:)` |
| `Task.sleep(nanoseconds:)` | `Task.sleep(for: .seconds(1))` |
| completion-handler APIs when an `async` one exists | the `async` API |
| `NSLocalizedString` | `String(localized:)` (through the `Strings` facade, see `apple-localization-best-practices.md`) |
| Combine in new code | `async` / `AsyncSequence` and `@Observable`; keep Combine where it's already in use, with `import Combine` |
| `user.contains(query)` for search | `localizedStandardContains(_:)` |

Also prefer `if let value {` shorthand, `if` / `switch` expressions, `some Protocol` over `any Protocol` where the type is fixed, and `Double` over `CGFloat` unless an API takes `CGFloat`.

## Errors

- **No `try!` or force unwrap in shipping code.** Use `guard let` / `do`-`catch`; when failure means a programmer error, `preconditionFailure("why")` with the reason. Tests unwrap with `#require`.
- **Don't swallow errors.** `try?` only when `nil` is a correct outcome; a failed user action surfaces to the user, and an unexpected failure is logged (`apple-logging-strategy.md`), never just `print`ed.
- **Error types are enums named for the domain** (`SyncError`), conform to `LocalizedError` when shown to users, and are thrown with typed throws (`throws(SyncError)`) inside a module where the set of failures is closed. Public library APIs keep untyped `throws` unless the error set is permanent.
- **Never catch and drop `CancellationError`**; rethrow it or let it propagate.
