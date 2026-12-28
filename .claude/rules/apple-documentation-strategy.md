---
description: Documentation strategy for Apple — what to document (and what not), DocC discipline, deprecation, samples, articles. Complements swift-docc-pro (mechanics review).
globs: "**/*.swift"
paths:
  - "**/*.swift"
must:
  - "Document every `public`/`open` symbol: summary line plus `- Parameter`, `- Returns`, `- Throws` where they apply."
  - "Link symbols with double backticks; single backticks don't link."
  - "Deprecate with `message:` and `renamed:` where applicable."
  - "Don't document generated code or restate the signature."
---

# Apple Documentation Strategy

*What* needs documentation and how it's shaped. This is the checklist; examples and reasons are in [`swift-docc-pro/references/documentation-strategy.md`](../skills/swift-docc-pro/references/documentation-strategy.md). For DocC mechanics, use `swift-docc-pro`.

## What to document

- **Every `public` and `open` symbol**, no exceptions for "obvious" API.
- **Shape**: a one-sentence summary line (under ~100 characters, ending in a period), a blank line, then discussion. `- Parameter` / `- Parameters:`, `- Returns:` for non-`Void`, `- Throws:` naming the error type and cases.
- **Add when it applies**: complexity when non-obvious, actor isolation and cancellation behavior, side effects (files, defaults, analytics), and preconditions.
- **Internal symbols** only for a non-obvious algorithm, a workaround (link the issue), or a concurrency invariant the signature doesn't show.

## What to skip

- Restating the signature, generated code (`Codable` synthesis, macro expansions), trivial accessors, facts the type system already encodes ("never returns nil"), and implementation details that may change.

## Mechanics

- **`///`** comments; **double backticks** to link symbols (` ``User/id`` `). Single backticks only format.
- **`// MARK: -`** organizes the source file; **`## Topics`** organizes the rendered page. Use both.
- **Over ~10 lines of prose** → a DocC Article in `<Module>.docc/` that the comment links to.
- **DocC doesn't compile inline samples.** Keep them short; samples that must keep building go in `Snippets/` and are embedded with `@Snippet(path:)`.
- DocC renders a Markdown subset; no HTML.

## Deprecation

- **`message:` is required** (why, and what to use instead), plus **`renamed:`** for a true rename so Xcode offers a fix-it.
- **Escalate over releases**: `deprecated` → `obsoleted:` → removed. No deprecation without a migration path.
