# Swift macros

Use this file when a package declares or depends on macros. The always-loaded checklist is `.claude/rules/apple-swift-macros.md`.

## Why macros are cheaper now

Before Swift 6.2, every package that used a macro compiled swift-syntax from source, which added minutes to clean builds and CI. From Swift 6.2 (Xcode 26), SwiftPM and Xcode fetch a prebuilt swift-syntax for macro targets. You can see it in the resolve log: "Downloading" means a prebuilt is being fetched, "Downloaded" means it was used, and no message means it fell back to source.

Prebuilts are skipped, and swift-syntax builds from source again, when:

- **A non-macro target anywhere in the graph depends on swift-syntax.** SwiftPM looks at every product of a directly referenced package, including products you don't link. Point-Free's `InlineSnapshotTesting` was a well-known case ([swift-snapshot-testing#1126](https://github.com/pointfreeco/swift-snapshot-testing/issues/1126)).
- **swift-syntax comes from a registry, a fork, or a local path** instead of `https://github.com/swiftlang/swift-syntax` at a released tag.
- **Prebuilts are turned off**: `--disable-experimental-prebuilts` (SwiftPM) or the `IDEPackageEnablePrebuilts` Xcode default set to `NO`. These are also the escape hatch when a prebuilt doesn't match the toolchain ("module compiled with Swift x cannot be imported"): turn them off, reset package caches, and file an issue.

When a library needs swift-syntax for something other than a macro, put that target behind an opt-in package trait (SE-0450) or in its own package, so apps that don't use it keep prebuilts. A trait that's on by default doesn't help.

## Package layout

```swift
// swift-tools-version: 6.2
import CompilerPluginSupport
import PackageDescription

let package = Package(
    name: "Builders",
    platforms: [.iOS(.v17), .macOS(.v14)],
    products: [
        .library(name: "Builders", targets: ["Builders"]),
    ],
    dependencies: [
        .package(url: "https://github.com/swiftlang/swift-syntax", "602.0.0"..<"605.0.0"),
    ],
    targets: [
        .macro(
            name: "BuildersPlugin",
            dependencies: [
                .product(name: "SwiftSyntaxMacros", package: "swift-syntax"),
                .product(name: "SwiftCompilerPlugin", package: "swift-syntax"),
            ]
        ),
        .target(name: "Builders", dependencies: ["BuildersPlugin"]),
        .testTarget(
            name: "BuildersPluginTests",
            dependencies: [
                "BuildersPlugin",
                .product(name: "SwiftSyntaxMacrosGenericTestSupport", package: "swift-syntax"),
            ]
        ),
    ]
)
```

- The library target holds only declarations and any runtime support types:

  ```swift
  @attached(member, names: named(Builder))
  @attached(extension, conformances: Buildable)
  public macro Buildable() = #externalMacro(module: "BuildersPlugin", type: "BuildableMacro")
  ```

- The plugin registers its macros once:

  ```swift
  @main
  struct BuildersPlugin: CompilerPlugin {
      let providingMacros: [any Macro.Type] = [BuildableMacro.self]
  }
  ```

- In a modular app (`apple-modular-architecture.md`), macros get their own module pair (`BuildersMacros` + `BuildersMacrosPlugin`) that features depend on. Don't put a `.macro` target inside a feature module.
- swift-syntax's major version tracks the Swift release (600 = 6.0, 602 = 6.2, 604 = 6.4). An app pins the one matching its toolchain. A library accepts the range of toolchains it supports and tests the lowest and highest in CI.

## Choosing a role

| Role | Use for |
|---|---|
| `@freestanding(expression)` | A value checked at compile time: `#URL("https://…")`, `#color("#FF8800")` |
| `@freestanding(declaration)` | Generating declarations at the call site (registration tables) |
| `@attached(member)` | Adding members: a nested `Builder`, `CodingKeys`, an `init` |
| `@attached(extension)` | Adding conformances and their requirements; prefer it to adding members for protocol conformance |
| `@attached(peer)` | A sibling declaration (an async overload of a completion-handler method, a mock) |
| `@attached(accessor)` / `memberAttribute` | Turning stored properties into computed ones, or annotating every member (how `@Observable` works) |

List every introduced name in the role's `names:` (`named(x)`, `prefixed(_)`, `suffixed(Mock)`, `overloaded`). `arbitrary` makes the compiler expand the macro just to look up names, which costs type-checking time in every file that uses it.

## Writing the expansion

- **Validate input and report it.** Emit a diagnostic at the offending node:

  ```swift
  enum BuildableDiagnostic: String, DiagnosticMessage {
      case notAStruct
      var message: String { "@Buildable can only be applied to a struct" }
      var diagnosticID: MessageID { MessageID(domain: "Builders", id: rawValue) }
      var severity: DiagnosticSeverity { .error }
  }

  guard declaration.is(StructDeclSyntax.self) else {
      context.diagnose(Diagnostic(node: node, message: BuildableDiagnostic.notAStruct))
      return []
  }
  ```

  Add a `FixIt` when the correction is mechanical (a missing `public`, a wrong argument label). Never `fatalError`, force-unwrap, or `preconditionFailure`: a crash in a plugin fails the build with a compiler crash instead of a message.
- **Hygiene**: `context.makeUniqueName("value")` for locals, fully qualified types (`Swift.Int`, `Foundation.URL`) so a client's own `URL` type doesn't capture the name, and the attached declaration's access level on generated members.
- **Build syntax with string interpolation into syntax nodes** (`DeclSyntax("public init(\(raw: params)) { … }")`) for readability; use the node builders for the parts that vary.
- **Purity**: plugins run sandboxed, with no file system or network, and may run more than once or in parallel. The same input must give the same output.
- **Keep the output small.** Generated code is type-checked in every file that uses the macro; move shared logic into a runtime function in the library target and have the expansion call it.

## Testing

Swift Testing through the generic test support (swift-syntax 600+):

```swift
import SwiftSyntaxMacrosGenericTestSupport
import Testing
@testable import BuildersPlugin

@Suite struct BuildableMacroTests {
    let macros: [String: MacroSpec] = ["Buildable": MacroSpec(type: BuildableMacro.self)]

    @Test func rejectsClasses() {
        assertMacroExpansion(
            "@Buildable class User {}",
            expandedSource: "class User {}",
            diagnostics: [DiagnosticSpec(message: "@Buildable can only be applied to a struct", line: 1, column: 1)],
            macroSpecs: macros,
            failureHandler: { Issue.record("\($0.message)") }
        )
    }
}
```

- Test the expanded source, every diagnostic, and every fix-it (`fixedSource:`).
- Point-Free's `swift-macro-testing` (`assertMacro { … } expansion: { … }`) records expansions inline and also works with Swift Testing. It depends on swift-syntax from a test target only, so it doesn't affect prebuilts.
- Add one compile test in a client target that uses the macro the way an app would, so a broken declaration fails CI even if expansion tests pass.

## Review checklist

- [ ] A macro is justified; no function, generic, or property wrapper would do.
- [ ] Only the `.macro` target and test targets depend on swift-syntax.
- [ ] swift-syntax comes from the GitHub URL at a released tag, in a range matching the supported toolchains.
- [ ] Every introduced name is declared; no `arbitrary`.
- [ ] Bad input produces diagnostics (with fix-its where mechanical); no traps.
- [ ] Generated code uses unique and fully qualified names and the right access level.
- [ ] Expansion tests cover output, diagnostics, and fix-its.
- [ ] Third-party macro packages were reviewed before they were trusted in Xcode; `-skipMacroValidation` is used only in CI.
