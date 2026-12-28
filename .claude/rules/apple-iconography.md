---
description: Apple iconography — SF Symbols (typed facade, rendering modes, variants, symbol effects, availability), custom symbols in asset catalogs, icon sizing via font, icon accessibility, and app icons built with Icon Composer (layered Liquid Glass icons, dark/tinted/clear variants)
globs: "**/*{View,Views,Screen,Scene,Style,Styles,Component,Components,Cell,Row,Sheet,Button,Card,Icon,Icons,Theme,Motion,Animation,Gallery,Preview,Previews}*.swift,**/{DesignSystem,UI,Views,Components}/**/*.swift"
paths:
  - "**/*{View,Views,Screen,Scene,Style,Styles,Component,Components,Cell,Row,Sheet,Button,Card,Icon,Icons,Theme,Motion,Animation,Gallery,Preview,Previews}*.swift"
  - "**/{DesignSystem,UI,Views,Components}/**/*.swift"
must:
  - "Use a typed `AppIcon` facade; no raw `systemName:` strings in features."
  - "Size symbols with fonts or `imageScale`, never `.resizable().frame(...)`; keep 44pt hit targets."
  - "Icon-only buttons keep a `Label` with `.labelStyle(.iconOnly)`; decorative icons are hidden."
  - "App icons come from Icon Composer, with no baked mask or shadow."
---

# Apple Iconography

Icons carry meaning, scale with Dynamic Type, read in every appearance, and say something to VoiceOver (or deliberately nothing). This is the checklist; the facade code, custom-symbol workflow, and app-icon details are in [`swift-design-system-pro/references/iconography-conventions.md`](../skills/swift-design-system-pro/references/iconography-conventions.md). Audit or scaffold with `swift-design-system-pro`.

## Symbols

- **SF Symbols first**; custom artwork only when nothing fits, made as **custom symbols** (Symbol Image Sets from an SF Symbols template), not PNGs. Never an SF Symbol as the app icon or logo.
- **A typed `AppIcon` facade** in the design-system module, cases named by meaning (`.delete`, not `.trash`). No raw `systemName:` strings in features: a typo or a too-new symbol renders nothing, silently.
- **A `CaseIterable` test** proves every case resolves, run on the minimum deployment target; fallbacks for newer symbols live in the facade.
- **`.forward` / `.backward`** names, never `.left` / `.right`, so glyphs mirror in RTL.
- **In a package, `bundle: .module`** for custom symbols and images; prefer generated asset symbols (`Image(.brandMark)`).

## Size, style, motion

- **Size through the font** (`.font`, `.imageScale`, `.fontWeight`); fixed slots use `@ScaledMetric`. Never `.resizable().frame(...)` on a symbol. Hit targets stay at least 44×44pt.
- **Rendering mode and variants per context**, set in a style: `.symbolVariant(.fill)` instead of `"heart.fill"`; don't pre-fill tab icons; `variableValue:` for levels. Colors from the theme.
- **Built-in symbol effects** (`.bounce`, `.replace`, `.pulse`) for meaning, not decoration; stop indefinite effects when the state ends and under Reduce Motion.

## Accessibility

- Decorative icons hidden (or inside a `Label`); icon-only buttons keep a `Label` with `.labelStyle(.iconOnly)`; standalone meaningful images get a localized label.
- State is never icon color alone; no emoji as icons.

## App icons

- **Icon Composer** `.icon` file, layered for Liquid Glass, with Default, Dark, Clear, and Tinted reviewed on purpose.
- **Flat, full-bleed art**: no baked mask, shadow, gloss, or border. A legacy 1024pt marketing image must be opaque; alternate icons must be listed in the build settings.
