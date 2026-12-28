---
description: Motion design for SwiftUI apps — purpose before properties, motion tokens in the DesignSystem module (springs and curves by role, a duration palette), entrance vs. exit timing, no linear spatial motion, render-only animatable properties, one hero per moment, Reduce Motion alternatives for every spatial or looping animation, haptics paired with feedback, and Lottie playback rules
globs: "**/*{View,Views,Screen,Scene,Style,Styles,Component,Components,Cell,Row,Sheet,Button,Card,Icon,Icons,Theme,Motion,Animation,Gallery,Preview,Previews}*.swift,**/{DesignSystem,UI,Views,Components}/**/*.swift"
paths:
  - "**/*{View,Views,Screen,Scene,Style,Styles,Component,Components,Cell,Row,Sheet,Button,Card,Icon,Icons,Theme,Motion,Animation,Gallery,Preview,Previews}*.swift"
  - "**/{DesignSystem,UI,Views,Components}/**/*.swift"
must:
  - "Animate from named motion tokens in the DesignSystem module, never ad hoc durations or curves at the call site."
  - "Every spatial, scaling, or looping animation has a Reduce Motion alternative (a crossfade or no animation)."
  - "Never use linear timing for movement; linear is only for spinners, progress, and timers."
  - "Motion never carries information alone and never blocks input while it plays."
---

# Apple Motion Design

Motion answers one question (where did this come from, did my tap work, what changed) and gets out of the way. Standard components (navigation, sheets, menus, toggles, Liquid Glass) already animate correctly; this covers custom moments. This is the checklist; token code, timing tables, and API examples are in [`motion-design-pro/references/swiftui-motion.md`](../skills/motion-design-pro/references/swiftui-motion.md). Design, spec, or review motion with `motion-design-pro`.

> **Sources.** Motion principles, timing tables, and patterns adapted from the LottieFiles [motion design skill](https://github.com/lottiefiles/motion-design-skill) (MIT, © 2025 LottieFiles), rewritten for SwiftUI and combined with Apple's Human Interface Guidelines (Motion) and SwiftUI animation documentation.

## Decide first

- **Name the purpose**: feedback, orientation, state change, attention (rarely), or delight (rarer). No purpose, no animation.
- **One or two properties** chosen from the purpose; **one motion personality** for the app; the same interaction animates the same way every time.

## Tokens and timing

- **Role-named `Motion` tokens in the DesignSystem module** (`feedback`, `standard`, `enter`, `exit`, `celebrate`), never ad hoc durations or curves at call sites.
- **Springs by default** (`.smooth`, `.snappy`, `.spring(duration:bounce:)`); curves for exits and fixed sequences. Bounce 0 for errors and destructive actions, at most 0.3 for celebrations.
- **Phone baseline**: press 0.1–0.15 s, card 0.2–0.3 s, sheet 0.25–0.35 s, screen 0.3–0.45 s. Exits run at about 65–75% of the entrance, decelerate in and accelerate out; never linear movement.

## Writing animations

- **Scope to a value** (`.animation(_, value:)` or `withAnimation`), never the value-less `.animation(_:)`.
- **Render-only properties** (`opacity`, `scaleEffect`, `offset`, `visualEffect`), not `frame` or `padding`, in lists.
- **Purpose-built APIs**: `.contentTransition(.numericText)`, `.symbolEffect`, `matchedGeometryEffect` / `.navigationTransition(.zoom)`, `PhaseAnimator`, `KeyframeAnimator`.
- **One hero per moment**; stagger 30–60 ms in reading order, total under ~500 ms. Never block input; let a new gesture interrupt.
- Pair feedback with `.sensoryFeedback` where the system would.

## Reduce Motion (owned here)

- **Every spatial, scaling, or looping animation** reads `accessibilityReduceMotion` and falls back to a crossfade or nothing; loops stop on a still frame; anything over ~5 s can be paused.
- **Motion never carries information alone**, and avoids vestibular triggers (large zooms, spins, parallax).

## Lottie

- One DesignSystem wrapper around `LottieView` (`.lottie` files); play once for feedback; a still frame under Reduce Motion; hidden from VoiceOver when decorative; theme colors through value providers.
