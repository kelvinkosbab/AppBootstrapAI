---
description: Apple design system and core UI components — a DesignSystem module with semantic color, type, spacing, and shape tokens; Dynamic Type-safe custom fonts; component styles (ButtonStyle/LabelStyle) over wrapper views; Liquid Glass adoption; environment theming; previews and a component gallery
globs: "**/*{View,Views,Screen,Scene,Style,Styles,Component,Components,Cell,Row,Sheet,Button,Card,Icon,Icons,Theme,Motion,Animation,Gallery,Preview,Previews}*.swift,**/{DesignSystem,UI,Views,Components}/**/*.swift"
paths:
  - "**/*{View,Views,Screen,Scene,Style,Styles,Component,Components,Cell,Row,Sheet,Button,Card,Icon,Icons,Theme,Motion,Animation,Gallery,Preview,Previews}*.swift"
  - "**/{DesignSystem,UI,Views,Components}/**/*.swift"
must:
  - "Features use role-named design tokens, never literal colors, fonts, or spacing."
  - "Custom fonts scale with Dynamic Type (`relativeTo:`); text styles are the type scale."
  - "Prefer styles (`ButtonStyle`, `LabelStyle`) over wrapper views, and system components first."
  - "Standard components adopt Liquid Glass for free; remove custom bar backgrounds and use glass only for floating controls."
---

# Apple Design System & Core UI Components

One module owns the app's look, and features build from it. This is the checklist; code, the theming pattern, and the adoption plan are in [`swift-design-system-pro/references/design-system-conventions.md`](../skills/swift-design-system-pro/references/design-system-conventions.md). Bootstrap or audit with `swift-design-system-pro`.

## The module

- **One `DesignSystem` module**: tokens, icons (`apple-iconography.md`), motion tokens (`apple-motion-design.md`), styles, components, previews. It depends on `Core` at most, never on features or their models.
- **Components take data and closures**, never view models; resources load from `Bundle.module`.

## Tokens

- **Colors by role** (`textPrimary`, `surfaceElevated`, `destructive`), never by hue; built on system semantic colors, with brand colors as asset-catalog sets that have Dark and High Contrast variants. Set the app tint once.
- **No literal colors** (`Color(red:…)`, hex) in feature code.
- **Text styles are the type scale**; custom fonts use `Font.custom(_:size:relativeTo:)` and are registered from `Bundle.module` at launch. Weight and design through modifiers.
- **A small spacing scale**, with `@ScaledMetric` next to text; **concentric corners** (`ConcentricRectangle`, `.containerShape`) instead of hardcoded radii; 44×44pt hit targets (36pt touch targets on macOS, `apple-mac-touch.md`).

## Liquid Glass

- Standard bars, sheets, menus, and button styles adopt it with the current SDK; **remove custom bar backgrounds and blurs**.
- **Glass only for the floating control layer** (`.glassEffect`, `GlassEffectContainer`, `.buttonStyle(.glass)`), never on content, never glass on glass. Check custom glass with Reduce Transparency and Increase Contrast.
- `UIDesignRequiresCompatibility` is a temporary opt-out, not a decision.

## Components

- **Styles before wrappers** (`ButtonStyle`, `LabelStyle`, `ToggleStyle`…); built-in styles when close enough; system components first (`ContentUnavailableView`, `LabeledContent`, `Gauge`).
- **Composite components use `@ViewBuilder` slots**, are stateless, do no I/O, and build accessibility in (merged elements, header traits).
- **Theming through `@Entry` environment values**, not global theme state; never force light mode app-wide.
- **`#Preview`s for every state** (disabled, loading, error, long text, Dark, AX5) and a component gallery.
