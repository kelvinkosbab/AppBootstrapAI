---
description: Enforce SwiftUI accessibility best practices for VoiceOver, Dynamic Type, Reduce Motion, and Bluetooth assistive tech (keyboards, switches, braille displays, hearing devices)
globs: "**/*.swift"
paths:
  - "**/*.swift"
must:
  - "Every interactive element has an `accessibilityLabel`; decorative images are `accessibilityHidden(true)`."
  - "Use semantic fonts (`.font(.headline)`), never `.font(.system(size:))`, so Dynamic Type works."
  - "Check `accessibilityReduceMotion` before animating; mirror context-menu actions in `accessibilityActions`."
  - "Localize every accessibility string."
---

# Accessibility Best Practices

Every view works with VoiceOver, Dynamic Type, Reduce Motion, and the Bluetooth hardware VoiceOver users pair (keyboards, switches, braille displays). This is the checklist; patterns and reasons are in [`swift-accessibility-pro/references/best-practices.md`](../skills/swift-accessibility-pro/references/best-practices.md). Audit with `swift-accessibility-pro`.

## VoiceOver

- **Interactive elements** get an `.accessibilityLabel` when the visible text doesn't say what they do; `.accessibilityHint` only when the action isn't obvious (destructive, affects other UI, disabled and why).
- **Compound rows** use `.accessibilityElement(children: .combine)`; **decorative images** are `.accessibilityHidden(true)`; **section headers** get `.accessibilityAddTraits(.isHeader)`.
- **Context menus and gesture-only actions** (swipe, long-press, drag) are mirrored in `.accessibilityActions`.
- **`.labelsHidden()`** on a `Picker` needs an `.accessibilityLabel` on the picker.
- **Localize every accessibility string** through the `Strings` facade; `.accessibilityIdentifier` is for UI tests and never localized.
- **Labels are braille output**: short, front-loaded, no emoji or decorative punctuation.

## Focus and announcements

- Focus returns to the presenter when a sheet or alert dismisses; move focus with `@AccessibilityFocusState` only after a state change the user caused (the first form error).
- Announce with `AccessibilityNotification.Announcement(…).post()`, sparingly; state already visible in a label needs no announcement.
- **Streaming text** (chat, Foundation Models): a localized "thinking" label while generating, the final text once done, no per-token announcements, decorative typing indicators hidden.

## Keyboard and switch input

- Everything interactive is reachable by Full Keyboard Access; a tap gesture on a plain view should be a `Button` (or get `.focusable()` and a role). Never hide the focus ring.
- Keep element order logical for Switch Control scanning.

## Visual

- **Semantic fonts** (`.font(.headline)`), never `.font(.system(size:))`; switch `HStack` to `VStack` at accessibility sizes; cap Dynamic Type only where layout truly breaks.
- **Contrast** at WCAG AA (4.5:1 body, 3:1 large) in light and dark; honor Increase Contrast and Differentiate Without Color; never state by color alone.
- **Reduce Motion**: every spatial or looping animation has an alternative, as `apple-motion-design.md` specifies.
- **Sound** never carries information alone; custom players honor system captions.

## App Store

- Claim an Accessibility Nutrition Label feature only when all common tasks pass with it on, and re-audit claims every release that touches UI.
