---
description: Writing and depending on Swift macros — when a macro is worth it, package layout, swift-syntax prebuilts and versions, diagnostics, expansion tests, and build-time trust
globs: "**/Package.swift,**/*Macro*.swift,**/*Macros/**/*.swift"
paths:
  - "**/Package.swift"
  - "**/*Macro*.swift"
  - "**/*Macros/**/*.swift"
must:
  - "Reach for a macro only when a function, generic, protocol extension, or property wrapper can't remove the boilerplate."
  - "Only `.macro` targets and their tests depend on swift-syntax; any other target that does turns off prebuilt swift-syntax for the whole graph."
  - "Report bad input as diagnostics with fix-its; never `fatalError` or `preconditionFailure` in an expansion."
  - "Test every macro with expansion tests that cover each diagnostic, not only the happy path."
---

# Swift Macros

With Swift 6.2+ (Xcode 26 and later), SwiftPM and Xcode download a prebuilt swift-syntax for macro targets instead of compiling it, which removed most of the build-time cost that kept teams away from macros. Detail, examples, and the testing setup are in [`swift-package-pro/references/macros.md`](../skills/swift-package-pro/references/macros.md).

## When to write one

- **Write a macro** for mechanical, type-driven code that would otherwise be hand-copied and drift: conformances from stored properties, memberwise builders, `CodingKeys` variants, compile-time-checked literals (`#URL("…")`), registration tables, test fixtures.
- **Don't** when a function, generic, protocol extension, property wrapper, or result builder can do it. A macro is harder to read, debug, and review than any of those.
- **Prefer an existing macro** (Apple's `@Observable`, `@Entry`, `#Preview`, `@Test`, or a maintained package) over writing your own.

## Package layout

- **Three targets**: a `.macro` target (the compiler plugin, `import SwiftSyntax…`), a library target that declares the macros with `#externalMacro(module:type:)` and is the only product clients use, and a test target for expansions. Put them in their own package or module (`FooMacros`, `FooMacrosPlugin`), not inside a feature module.
- **Only the `.macro` target and its tests depend on swift-syntax.** A regular target that imports swift-syntax (an inline-snapshot helper, a code generator) makes SwiftPM build swift-syntax from source for every macro in the graph. Gate such a target behind an opt-in package trait or move it to its own package.
- **Depend on swift-syntax by its GitHub URL at a released tag**; prebuilts key off that identity, not a registry or a fork. Apps use the version that matches their toolchain (`from: "604.0.0"` for Swift 6.4); libraries accept a range covering the toolchains they support (`"602.0.0"..<"605.0.0"`).

## Writing the expansion

- **Diagnostics, not crashes**: throw or emit a `Diagnostic` pointing at the offending syntax, with a `FixIt` when the fix is mechanical. A trap in a macro crashes the compiler for every client.
- **Declare every name** the macro introduces (`names: named(init), named(CodingKeys)`, `prefixed(_)`); avoid `arbitrary`, which makes the compiler expand the macro just to look up names.
- **Generate hygienic code**: unique names from `context.makeUniqueName(_:)`, fully qualified types (`Swift.String`), and access levels that match the attached declaration.
- **Expansions are pure**: no file, network, or environment access, and the same input always produces the same output.
- **Prefer `extension` macros** to add conformances, and keep generated code small; it is compiled in every file that uses the macro.

## Testing and trust

- **Expansion tests for every macro**, covering the generated source and each diagnostic and fix-it. Swift Testing works through `SwiftSyntaxMacrosGenericTestSupport` (`assertMacroExpansion(…, failureHandler:)`) or Point-Free's `swift-macro-testing`.
- **Third-party macros run code at build time.** Review a macro package before trusting it in Xcode, pin it like any dependency, and keep `-skipMacroValidation` to CI jobs that build pinned, reviewed dependencies.
