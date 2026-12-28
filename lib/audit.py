#!/usr/bin/env python3
"""AppBootstrapAI installer — `audit` action.

Read-only health check of a target repo against the bundle: is the bundle
installed and current, and where does the code break the rules it ships? Each
finding names the rule it comes from and the skill to load for a deep review,
so an agent of any vendor can turn the output into a focused audit instead of
reading the whole tree.

The checks are deliberately cheap and high-signal (regexes and file-presence
tests). They find *where to look*; judgment comes from the skills. See
playbooks/sync-and-audit.md for the agent workflow built on top of this.

Invoked by install.sh's `audit` verb:

    python3 lib/audit.py --target DIR --bundle /abs/bundle/root \\
        --bundle-commit SHA --recommended "<cats>" --all "<cats>" \\
        [--json] [--fail-on high|medium|low] \\
        [--baseline PATH | --no-baseline] [--write-baseline [--baseline-reason TEXT]] \\
        [--no-install-check] [--steering-only] [--topic NAME]

--no-install-check drops the "not installed / outdated" findings, for auditing
a repo without adopting the bundle (playbooks/audit.md).

The repo's own AI steering files (CLAUDE.md, AGENTS.md, Cursor/Copilot/Kiro
rules, skills, settings) are checked too; see lib/steering.py. Their findings
have ids starting with `steering-`, and the `steering` key inventories the
files. --steering-only skips the code checks and reports just those.

--topic NAME (from lib/topics.json, e.g. concurrency or architecture) keeps
only the findings and deep reviews for that area and lists the rule and skill
files to read, so a single-area audit loads only that area's guidance.

A baseline (default .claude/appbootstrap-audit-baseline.json) records
accepted findings as per-file counts, each with a reason. Baselined findings
are reported separately and never trip --fail-on, so CI fails only on new
problems. Counts per file (not line numbers) keep it stable as code moves.

Exit code: 0, or 2 when --fail-on is set and a non-baselined finding at or
above that severity exists.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from dataclasses import dataclass, field

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import recommend  # noqa: E402  (sibling module; shares detection logic)
import steering  # noqa: E402  (AI steering-file checks)

SEVERITIES = ("high", "medium", "low")
SEV_RANK = {s: i for i, s in enumerate(SEVERITIES)}
MAX_LOCATIONS = 5
MAX_READ_BYTES = 2_000_000
DEFAULT_BASELINE = os.path.join(".claude", "appbootstrap-audit-baseline.json")
TOPICS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "topics.json")


def load_topics() -> dict:
    with open(TOPICS_PATH, encoding="utf-8") as fh:
        return {k: v for k, v in json.load(fh).items() if not k.startswith("_")}
# Install-state findings are fixed by running the installer, never accepted.
UNBASELINABLE = {"bundle-outdated", "bundle-not-installed"}

# Agent-config dirs hold the bundle's own rule text, which quotes every
# anti-pattern on purpose. Never scan them.
SKIP_DIRS = recommend.SKIP_DIRS | {".claude", ".cursor", ".kiro", ".gemini", ".codex"}

SCAN_EXTS = {".swift", ".m", ".mm", ".h", ".kt", ".kts", ".gradle", ".xml",
             ".plist", ".xcstrings", ".strings", ".json", ".properties", ".txt", ".xcconfig"}

# Files whose embedded API keys are public by design (Firebase client config).
PUBLIC_KEY_FILES = {"google-services.json", "GoogleService-Info.plist"}

SECRET_PATTERN = re.compile(r"AIza[0-9A-Za-z_\-]{35}|sk-ant-[A-Za-z0-9_\-]{20,}|\bsk-(?:proj-)?[A-Za-z0-9]{32,}")

AI_BRANDS = r"\b(ChatGPT|OpenAI|Anthropic|Claude|Gemini|Grok|Copilot)\b"

# A quoted storage key that names a credential ("authToken", "api_key").
SECRET_KEY = r"\"[^\"\n]*(?i:token|password|passwd|secret|api_?key|credential)[^\"\n]*\""


@dataclass
class Check:
    id: str
    title: str
    severity: str
    platform: str            # apple | android | any
    exts: frozenset
    pattern: re.Pattern
    rule: object             # rule filename, or {"apple": …, "android": …} for "any" checks
    skill: str | None
    fix: str
    skip_tests: bool = False
    path_ok: object = None   # optional callable(rel_path) -> bool


@dataclass
class Finding:
    id: str
    title: str
    severity: str
    rule: str | None
    skill: str | None
    fix: str
    count: int = 0
    locations: list = field(default_factory=list)
    all_locations: list = field(default_factory=list)
    baselined: int = 0

    def add(self, loc: str) -> None:
        self.count += 1
        self.all_locations.append(loc)
        if len(self.locations) < MAX_LOCATIONS:
            self.locations.append(loc)


def _loc_file(loc: str) -> str:
    """'Sources/A.swift:12' -> 'Sources/A.swift'; non-line locations stay as is."""
    head, sep, tail = loc.rpartition(":")
    return head if sep and tail.isdigit() else loc


def _per_file(f: Finding) -> dict:
    counts: dict = {}
    for loc in f.all_locations:
        counts[_loc_file(loc)] = counts.get(_loc_file(loc), 0) + 1
    return counts


def _exts(*e):
    return frozenset(e)


def _is_test(rel: str) -> bool:
    low = rel.lower()
    base = os.path.basename(rel)
    return ("/tests/" in "/" + low or "/test/" in "/" + low or "/androidtest/" in "/" + low
            or base.endswith(("Tests.swift", "Test.swift", "Test.kt", "Tests.kt")))


def _in_theme(rel: str) -> bool:
    low = rel.lower()
    return "designsystem" in low or "/theme/" in low or "/ui/theme" in low


def _is_listing(rel: str) -> bool:
    return rel.startswith("fastlane/metadata/") or "/src/main/play/" in "/" + rel


SWIFT = _exts(".swift")
OBJC_SWIFT = _exts(".swift", ".m", ".mm")
KOTLIN = _exts(".kt")

CHECKS = [
    # --- Apple ---------------------------------------------------------------
    Check("swift-unchecked-sendable", "`@unchecked Sendable` silences data-race checking",
          "high", "apple", SWIFT, re.compile(r"@unchecked\s+Sendable"),
          "apple-swift6-strict-concurrency.md", "swift-concurrency-pro",
          "Redesign the type (actor, value type, or @MainActor) instead of opting out."),
    Check("swift-force-try", "`try!` crashes on the first thrown error",
          "high", "apple", SWIFT, re.compile(r"\btry!"),
          "apple-modern-swift.md", "swift-error-handling-pro",
          "Use do/catch and log the error.", skip_tests=True),
    Check("swift-uiscreen-main", "`UIScreen.main` is wrong on multi-display and resizable apps",
          "high", "apple", OBJC_SWIFT, re.compile(r"UIScreen\.main\b|\[UIScreen mainScreen\]"),
          "apple-adaptive-layout.md", "swift-adaptive-layout-pro",
          "Read the screen from the window scene, and scale from traitCollection.displayScale."),
    Check("swift-idiom-layout", "Layout branches on device idiom instead of size class",
          "medium", "apple", OBJC_SWIFT, re.compile(r"userInterfaceIdiom\s*==|UIUserInterfaceIdiomPad"),
          "apple-adaptive-layout.md", "swift-adaptive-layout-pro",
          "Branch on horizontalSizeClass / available space."),
    Check("swift-orientation-layout", "Layout branches on device or interface orientation",
          "medium", "apple", OBJC_SWIFT,
          re.compile(r"UIDevice\.current\.orientation|\binterfaceOrientation\b\.is|statusBarOrientation|UIInterfaceOrientationIsLandscape|UIInterfaceOrientationIsPortrait"),
          "apple-adaptive-layout.md", "swift-adaptive-layout-pro",
          "Branch on size classes or the scene's geometry; Duo's inner display ignores supported orientations."),
    Check("swift-hinge-force-unwrap", "Force-unwrapped hinge crashes on every device without one",
          "high", "apple", SWIFT, re.compile(r"\.hinge!"),
          "apple-adaptive-layout.md", "swift-adaptive-layout-pro",
          "Unwrap with if let: the hinge is nil on non-folding devices and Duo's outer display."),
    Check("swift-symmetric-safe-area", "Safe-area math assumes opposite insets are equal",
          "medium", "apple", SWIFT, re.compile(r"safeAreaInsets\.(left|right|top|bottom)\s*\*\s*2"),
          "apple-adaptive-layout.md", "swift-adaptive-layout-pro",
          "Inset the rect: view.bounds.inset(by: view.safeAreaInsets)."),
    Check("swift-dispatch-main", "`DispatchQueue.main.async` instead of structured concurrency",
          "medium", "apple", SWIFT, re.compile(r"DispatchQueue\.main\.async"),
          "apple-swift6-strict-concurrency.md", "swift-concurrency-pro",
          "Use @MainActor isolation and async/await."),
    Check("swift-observable-object", "`ObservableObject` / `@Published` instead of `@Observable`",
          "low", "apple", SWIFT,
          re.compile(r":\s*(?:[\w.]+\s*,\s*)*ObservableObject\b|@(?:Published|StateObject|ObservedObject|EnvironmentObject)\b"),
          "apple-modern-swift.md", "swiftui-pro",
          "Migrate to an @Observable class owned with @State and injected with @Environment(Type.self)."),
    Check("swift-navigation-view", "`NavigationView` is deprecated",
          "medium", "apple", SWIFT, re.compile(r"\bNavigationView\s*[{(]"),
          "apple-modern-swift.md", "swiftui-pro",
          "Use NavigationStack or NavigationSplitView with navigationDestination(for:)."),
    Check("swift-soft-deprecated-modifier", "Soft-deprecated SwiftUI modifier (no compiler warning)",
          "low", "apple", SWIFT, re.compile(r"\.(?:foregroundColor|cornerRadius|navigationBarHidden)\("),
          "apple-modern-swift.md", "swiftui-pro",
          "Use foregroundStyle, clipShape(.rect(cornerRadius:)), and toolbarVisibility."),
    Check("swift-onappear-task", "`Task` started in `onAppear` isn't cancelled with the view",
          "low", "apple", SWIFT, re.compile(r"\.onAppear\s*\{\s*Task\b"),
          "apple-modern-swift.md", "swiftui-pro",
          "Use .task { } (or .task(id:)), which SwiftUI cancels when the view disappears."),
    Check("swift-print", "`print()` / `NSLog` in shipping code",
          "medium", "apple", OBJC_SWIFT, re.compile(r"^\s*(print|debugPrint|NSLog)\s*\("),
          "apple-logging-strategy.md", "swift-logging-pro",
          "Log through os.Logger with a subsystem, category, and privacy markers.", skip_tests=True),
    Check("swift-fixed-font", "Fixed-size fonts ignore Dynamic Type",
          "medium", "apple", OBJC_SWIFT, re.compile(r"\.system\(size:|systemFontOfSize:"),
          "apple-accessibility-best-practices.md", "swift-accessibility-pro",
          "Use text styles (.body, .headline) or Font.custom(_:size:relativeTo:)."),
    Check("swift-raw-symbol", "Raw SF Symbol strings at call sites",
          "low", "apple", SWIFT, re.compile(r"systemName:\s*\""),
          "apple-iconography.md", "swift-design-system-pro",
          "Route symbols through a typed AppIcon facade with a resolves-on-min-OS test.",
          path_ok=lambda rel: not _in_theme(rel)),
    Check("swift-literal-color", "Literal colors in feature code",
          "low", "apple", SWIFT, re.compile(r"Color\(\s*red:|UIColor\(\s*red:|Color\(hex"),
          "apple-design-system.md", "swift-design-system-pro",
          "Use role-named tokens built on semantic colors.",
          path_ok=lambda rel: not _in_theme(rel)),
    Check("swift-text-literal", "Hardcoded English in `Text(\"…\")`",
          "low", "apple", SWIFT, re.compile(r"\bText\(\s*\"[A-Za-z][^\"]*\s[^\"]*\"\s*\)"),
          "apple-localization-best-practices.md", "localization-pro",
          "Route UI strings through the typed Strings facade.", skip_tests=True),
    Check("swift-mouse-override", "Mouse-method override gets only single-finger touch emulation",
          "medium", "apple", OBJC_SWIFT,
          re.compile(r"override\s+func\s+mouse(Down|Dragged|Up)\(with|-\s*\(void\)\s*mouse(Down|Dragged|Up):"),
          "apple-mac-touch.md", "swiftui-pro",
          "Use NSControl.Events, delegate methods, or a gesture recognizer (fine inside an NSGestureRecognizer subclass).",
          skip_tests=True),
    Check("swift-tracking-loop", "Event-tracking loop can't receive touch (macOS 27)",
          "medium", "apple", OBJC_SWIFT,
          re.compile(r"nextEvent\(matching:|trackEvents\(matching:|nextEventMatchingMask:|trackEventsMatchingMask:"),
          "apple-mac-touch.md", "swiftui-pro",
          "Replace with a gesture recognizer, or add a touch-only one (buttonMask = 0) beside the loop.",
          skip_tests=True),

    Check("swift-timer-retains-self", "Timer or display link retains `self` as its target",
          "medium", "apple", OBJC_SWIFT,
          re.compile(r"scheduledTimer\(timeInterval:[^\n]*target:\s*self|scheduledTimerWithTimeInterval:[^\n]*target:\s*self"
                     r"|CADisplayLink\(target:\s*self|displayLinkWithTarget:\s*self"),
          "apple-memory-management.md", "swift-memory-storage-pro",
          "Use the block-based Timer with [weak self] (or a weak proxy target) and invalidate it on disappear.",
          skip_tests=True),
    Check("swift-assign-on-self", "`assign(to:on: self)` retains `self`",
          "medium", "apple", SWIFT, re.compile(r"\.assign\(to:\s*\\[^,\n]+,\s*on:\s*self\s*\)"),
          "apple-memory-management.md", "swift-memory-storage-pro",
          "Use assign(to: &$property), which doesn't retain self."),
    Check("swift-strong-delegate", "Delegate held strongly",
          "medium", "apple", SWIFT,
          re.compile(r"^(?!.*\b(?:weak|unowned)\b)(?!.*\{\s*get)\s*(?:@\w+\s+)*"
                     r"(?:(?:public|internal|private|fileprivate|open|package)(?:\(set\))?\s+)*"
                     r"var\s+\w*[dD]elegate\s*:\s*[A-Za-z(]"),
          "apple-memory-management.md", "swift-memory-storage-pro",
          "Declare it weak var with an AnyObject-constrained protocol."),
    Check("swift-full-image-decode", "Image decoded at full size",
          "low", "apple", SWIFT, re.compile(r"UIImage\(\s*(data|contentsOfFile):|NSImage\(\s*(data|contentsOf):"),
          "apple-memory-management.md", "swift-memory-storage-pro",
          "For thumbnails and lists, downsample with preparingThumbnail(of:) or ImageIO.", skip_tests=True),
    Check("swift-secret-in-defaults", "Credential stored in UserDefaults",
          "medium", "apple", SWIFT, re.compile(r"(?:UserDefaults|@AppStorage\()[^\n]*" + SECRET_KEY),
          "apple-storage-management.md", "swift-memory-storage-pro",
          "Keep tokens and passwords in the Keychain with an explicit accessibility class.", skip_tests=True),
    Check("swift-cache-in-documents", "Cache or download written to Documents (backed up)",
          "medium", "apple", SWIFT,
          re.compile(r"(?:documentsDirectory|\.documentDirectory)[^\n]*(?i:cache|thumbnail|download)"),
          "apple-storage-management.md", "swift-memory-storage-pro",
          "Caches go in Caches; offline content in Application Support excluded from backup.",
          skip_tests=True),
    Check("swift-open-app-when-run", "`openAppWhenRun` is deprecated (iOS 26)",
          "low", "apple", SWIFT, re.compile(r"\bopenAppWhenRun\b"),
          "apple-app-intents.md", "app-intents-pro",
          "Declare static var supportedModes: IntentModes (gate on iOS 26 when the target is lower)."),
    Check("swift-assistant-schema-macro", "Deprecated `@Assistant*` schema macro",
          "medium", "apple", SWIFT, re.compile(r"@Assistant(Intent|Entity|Enum)\b"),
          "apple-app-intents.md", "app-intents-pro",
          "Rename to @AppIntent / @AppEntity / @AppEnum and keep the schema: argument."),
    Check("xcconfig-pointer-auth-off", "Pointer authentication turned off",
          "low", "apple", _exts(".xcconfig"), re.compile(r"^\s*ENABLE_POINTER_AUTHENTICATION\s*=\s*NO\b"),
          "apple-build-security.md", "xcode-security-pro",
          "Keep it on; override only on a target linking an arm64e-less binary and record why."),
    Check("xcconfig-enhanced-security-off", "Enhanced Security explicitly disabled",
          "medium", "apple", _exts(".xcconfig"), re.compile(r"^\s*ENABLE_ENHANCED_SECURITY\s*=\s*NO\b"),
          "apple-build-security.md", "xcode-security-pro",
          "Enable it at project level, or record the reason in docs/xcode-security-settings.md."),

    # --- Android -------------------------------------------------------------
    Check("kt-global-scope", "`GlobalScope` outlives every lifecycle",
          "high", "android", KOTLIN, re.compile(r"\bGlobalScope\b"),
          "android-coroutines-best-practices.md", "android-coroutines-pro",
          "Use viewModelScope, lifecycleScope, an injected app scope, or WorkManager."),
    Check("kt-run-blocking", "`runBlocking` in app code blocks the caller",
          "medium", "android", KOTLIN, re.compile(r"\brunBlocking\b"),
          "android-coroutines-best-practices.md", "android-coroutines-pro",
          "Make the caller suspend or launch in a proper scope.", skip_tests=True),
    Check("kt-collect-as-state", "`collectAsState()` keeps collecting in the background",
          "medium", "android", KOTLIN, re.compile(r"\.collectAsState\("),
          "android-compose-best-practices.md", "android-compose-pro",
          "Use collectAsStateWithLifecycle()."),
    Check("kt-android-log", "`android.util.Log` instead of Timber",
          "medium", "android", KOTLIN, re.compile(r"^\s*import android\.util\.Log\b|\bLog\.[vdiwe]\("),
          "android-logging-strategy.md", None,
          "Log through Timber with a release tree that strips debug logs.", skip_tests=True),
    Check("kt-announce", "`announceForAccessibility` is deprecated (Android 16)",
          "medium", "android", KOTLIN, re.compile(r"announceForAccessibility\("),
          "android-accessibility-best-practices.md", "android-accessibility-pro",
          "Use liveRegion, paneTitle, or stateDescription semantics."),
    Check("kt-literal-color", "Literal colors in feature composables",
          "low", "android", KOTLIN, re.compile(r"\bColor\(0x[0-9A-Fa-f]{6,8}\)"),
          "android-design-system.md", "android-design-system-pro",
          "Read MaterialTheme.colorScheme roles or extended tokens.",
          path_ok=lambda rel: not _in_theme(rel)),
    Check("kt-empty-content-description", "`contentDescription = \"\"` instead of null",
          "low", "android", KOTLIN, re.compile(r"contentDescription\s*=\s*\"\""),
          "android-iconography.md", "android-accessibility-pro",
          "Pass null for decorative icons; a string resource for meaningful ones."),
    Check("kt-kapt", "kapt instead of KSP",
          "low", "android", _exts(".kts", ".gradle"), re.compile(r"\bkapt\(|kotlin-kapt|kotlin\(\"kapt\"\)"),
          "android-gradle-conventions.md", "android-gradle-architecture-pro",
          "Move annotation processors (Hilt, Room, Moshi) to KSP."),
    Check("kt-icons-extended", "`material-icons-extended` pulled in for a few glyphs",
          "low", "android", _exts(".kts", ".gradle", ".toml"), re.compile(r"material-icons-extended"),
          "android-iconography.md", "android-design-system-pro",
          "Import the Material Symbols you use as vector drawables behind AppIcons."),
    Check("kt-requested-orientation", "Runtime orientation lock (ignored on large screens since Android 16)",
          "medium", "android", KOTLIN, re.compile(r"\brequestedOrientation\s*=|setRequestedOrientation\("),
          "android-large-screen-best-practices.md", "android-adaptive-layout-pro",
          "Remove the call and adapt the layout with window size classes.", skip_tests=True),
    Check("kt-device-heuristic", "Device-type check instead of a window size class",
          "medium", "android", KOTLIN,
          re.compile(r"\bsmallestScreenWidthDp\b|SCREENLAYOUT_SIZE_(LARGE|XLARGE)|\bisTablet\b"),
          "android-large-screen-best-practices.md", "android-adaptive-layout-pro",
          "Branch on currentWindowAdaptiveInfoV2().windowSizeClass, read once at the screen root.",
          skip_tests=True),
    Check("kt-window-size-class-v1", "Deprecated window size class API",
          "low", "android", KOTLIN,
          re.compile(r"\bWindow(Width|Height)SizeClass\.|\bcurrentWindowAdaptiveInfo\("),
          "android-large-screen-best-practices.md", "android-adaptive-layout-pro",
          "Use currentWindowAdaptiveInfoV2() and isWidthAtLeastBreakpoint(...); it includes large and extra-large."),
    Check("kt-display-metrics", "Display metrics used where the window size matters",
          "low", "android", KOTLIN,
          re.compile(r"\.defaultDisplay\b|displayMetrics\.(widthPixels|heightPixels)"),
          "android-large-screen-best-practices.md", "android-adaptive-layout-pro",
          "Use WindowMetricsCalculator, LocalWindowInfo, or the size class; the window isn't the display.",
          skip_tests=True),

    Check("kt-static-field-leak", "`StaticFieldLeak` suppressed: a Context or View held statically",
          "high", "android", KOTLIN, re.compile(r"@SuppressLint\(\s*\"StaticFieldLeak\"\s*\)"),
          "android-memory-management.md", "android-memory-storage-pro",
          "Hold the application context (@ApplicationContext) or nothing; remove the suppression."),
    Check("kt-viewmodel-holds-ui", "ViewModel holds an Activity, Fragment, or View",
          "high", "android", KOTLIN,
          re.compile(r"class\s+\w+\s*(?:@Inject\s+constructor\s*)?\([^)]*:\s*(?:\w*Activity|Fragment|View)\b[^)]*\)\s*:\s*(?:Android)?ViewModel\("),
          "android-memory-management.md", "android-memory-storage-pro",
          "Pass data or @ApplicationContext; ViewModels outlive the screen across configuration changes."),
    Check("kt-large-heap", "`android:largeHeap` papers over memory problems",
          "medium", "android", _exts(".xml"), re.compile(r"android:largeHeap=\"true\""),
          "android-memory-management.md", "android-memory-storage-pro",
          "Remove it and fix the footprint: bitmap sizes, bounded caches, leaks."),
    Check("kt-full-bitmap-decode", "Bitmap decoded without sampling",
          "low", "android", KOTLIN, re.compile(r"BitmapFactory\.decode(File|Stream|ByteArray|Resource)\("),
          "android-memory-management.md", "android-memory-storage-pro",
          "Load through Coil/Glide, or decode at target size (ImageDecoder.setTargetSize, inSampleSize).",
          skip_tests=True),
    Check("kt-prefs-commit", "SharedPreferences `commit()` blocks the calling thread",
          "medium", "android", KOTLIN, re.compile(r"\bedit\(\)[^\n]*\.commit\(\)|\bedit\(\s*commit\s*=\s*true"),
          "android-storage-management.md", "android-memory-storage-pro",
          "Move the setting to DataStore; at minimum use apply() off the main thread.", skip_tests=True),
    Check("kt-secret-in-prefs", "Credential stored in plain preferences",
          "medium", "android", KOTLIN,
          re.compile(r"(?:putString\(|stringPreferencesKey\()\s*" + SECRET_KEY),
          "android-storage-management.md", "android-memory-storage-pro",
          "Encrypt with an Android Keystore key (directly or via Tink) and exclude it from backup.",
          skip_tests=True),
    Check("kt-security-crypto", "Deprecated `security-crypto` (EncryptedSharedPreferences / EncryptedFile)",
          "medium", "android", _exts(".kt", ".kts", ".gradle", ".toml"),
          re.compile(r"\bEncryptedSharedPreferences\b|\bEncryptedFile\b|security-crypto"),
          "android-storage-management.md", "android-memory-storage-pro",
          "Encrypt with a Keystore-backed key (Cipher or Tink) and store in DataStore or files."),
    Check("kt-external-storage-path", "Deprecated shared-storage path API (scoped storage)",
          "medium", "android", KOTLIN,
          re.compile(r"getExternalStorageDirectory\(|getExternalStoragePublicDirectory\("),
          "android-storage-management.md", "android-memory-storage-pro",
          "Use getExternalFilesDir() for app files, MediaStore for media, or SAF for documents."),
    Check("kt-main-thread-queries", "Room main-thread queries allowed",
          "medium", "android", KOTLIN, re.compile(r"\.allowMainThreadQueries\(\)"),
          "android-storage-management.md", "android-memory-storage-pro",
          "Remove it; query from suspend functions or Flow on Dispatchers.IO.", skip_tests=True),

    # --- Both ----------------------------------------------------------------
    Check("hardcoded-secret", "API key or token committed in source",
          "high", "any", _exts(".swift", ".m", ".kt", ".kts", ".gradle", ".plist", ".xml",
                               ".json", ".properties"),
          SECRET_PATTERN, None, None,
          "Remove it, rotate the key, and route calls through a backend or Firebase App Check.",
          path_ok=lambda rel: os.path.basename(rel) not in PUBLIC_KEY_FILES),
    Check("ai-brand-in-ui", "Third-party AI brand name in user-facing text",
          "medium", "any", _exts(".swift", ".kt", ".xml", ".xcstrings", ".strings", ".txt"),
          re.compile(r"\"[^\"\n]*" + AI_BRANDS + r"[^\"\n]*\"|>[^<\n]*" + AI_BRANDS + r"[^<\n]*<"),
          {"apple": "apple-regional-compliance.md", "android": "android-regional-compliance.md"},
          "store-compliance-pro",
          "Describe the capability (\"AI assistant\"); name a provider only on the region-gated consent screen.",
          path_ok=lambda rel: not rel.endswith(".txt") or _is_listing(rel)),
]

COMMENT_PREFIXES = ("//", "*", "/*", "#", "<!--")


def scan_sources(target: str, platforms: set, findings: dict) -> dict:
    """Walk the tree once, applying line checks. Returns facts for structural checks."""
    facts = {"source_files": 0, "uses_userdefaults": False, "privacy_manifests": [],
             "disk_space_api": None, "file_timestamp_api": None,
             "build_scripts": 0, "leakcanary": False,
             "scene_manifest": False, "swiftui_app": False, "uikit_delegate": False,
             "android_manifests": [], "launcher_icons": [],
             "implementation_only": None, "ld_classic": None}
    active = [c for c in CHECKS if c.platform == "any" or c.platform in platforms]

    for root, dirs, files in os.walk(target):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.endswith(".xcworkspace")
                   and not d.endswith(".xcodeproj")]
        for fn in files:
            path = os.path.join(root, fn)
            rel = os.path.relpath(path, target).replace(os.sep, "/")
            ext = os.path.splitext(fn)[1].lower()
            if fn == "PrivacyInfo.xcprivacy":
                facts["privacy_manifests"].append(path)
            if ext not in SCAN_EXTS and ext != ".toml":
                continue
            if ext in (".swift", ".m", ".mm", ".kt"):
                facts["source_files"] += 1
            try:
                if os.path.getsize(path) > MAX_READ_BYTES:
                    continue
                with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                    text = fh.read()
            except OSError:
                continue
            _collect_facts(fn, rel, ext, text, facts)
            _motion_loops(rel, ext, text, platforms, findings)

            applicable = [c for c in active if ext in c.exts
                          and not (c.skip_tests and _is_test(rel))
                          and (c.path_ok is None or c.path_ok(rel))]
            if not applicable:
                continue
            for lineno, line in enumerate(text.splitlines(), 1):
                stripped = line.lstrip()
                is_comment = stripped.startswith(COMMENT_PREFIXES)
                for c in applicable:
                    if is_comment and c.id != "hardcoded-secret":
                        continue
                    if c.pattern.search(line):
                        _finding(findings, c, ext).add(f"{rel}:{lineno}")
    return facts


_DISK_SPACE_API = re.compile(r"volumeAvailableCapacity|volumeTotalCapacity|systemFreeSize|systemSize\b|\bstatv?fs\(")
_FILE_TIMESTAMP_API = re.compile(
    r"contentModificationDateKey|creationDateKey|contentAccessDateKey|FileAttributeKey\.(creationDate|modificationDate)"
    r"|\[\.(creationDate|modificationDate)\]|attributesOfItem\(atPath")


_MOTION_LOOP = {
    ".swift": re.compile(r"\.repeatForever\(|loopMode:\s*\.loop\b|\.playing\(loopMode:\s*\.loop"),
    ".kt": re.compile(r"\brememberInfiniteTransition\(|\binfiniteRepeatable\(|LottieConstants\.IterateForever"),
}
_REDUCED_MOTION = re.compile(
    r"accessibilityReduceMotion|isReduceMotionEnabled|ANIMATOR_DURATION_SCALE|areAnimatorsEnabled"
    r"|(?i:reduce[d]?_?motion)")


def _motion_loops(rel, ext, text, platforms, findings) -> None:
    """A looping animation in a file that never consults the reduced-motion setting."""
    pattern = _MOTION_LOOP.get(ext)
    platform = "apple" if ext == ".swift" else "android"
    if not pattern or platform not in platforms or _is_test(rel) or _REDUCED_MOTION.search(text):
        return
    line = _first_line(text, pattern)
    if not line:
        return
    fid = f"{'swift' if platform == 'apple' else 'kt'}-motion-loop-no-reduce-motion"
    f = findings.setdefault(fid, Finding(
        fid, "Looping animation ignores reduced motion", "medium",
        f"{platform}-motion-design.md", "motion-design-pro",
        "Show a still frame (or a slow opacity change) when the person turns motion off."))
    f.add(f"{rel}:{line}")


def _first_line(text, pattern):
    m = pattern.search(text)
    return text.count("\n", 0, m.start()) + 1 if m else None


def _collect_facts(fn, rel, ext, text, facts) -> None:
    if ext == ".swift":
        if "UserDefaults" in text or "@AppStorage" in text:
            facts["uses_userdefaults"] = True
        if not _is_test(rel):
            for key, pattern in (("disk_space_api", _DISK_SPACE_API),
                                 ("file_timestamp_api", _FILE_TIMESTAMP_API)):
                line = facts[key] is None and _first_line(text, pattern)
                if line:
                    facts[key] = f"{rel}:{line}"
    if ext == ".swift":
        if re.search(r":\s*App\s*\{", text):
            facts["swiftui_app"] = True
        if "@UIApplicationMain" in text or re.search(r"\bUIApplicationDelegate\b", text):
            facts["uikit_delegate"] = True
        if "@_implementationOnly" in text and not facts["implementation_only"]:
            line = _first_line(text, re.compile(r"@_implementationOnly"))
            facts["implementation_only"] = f"{rel}:{line}"
    if ext in (".kts", ".gradle", ".toml"):
        facts["build_scripts"] += 1
        if "leakcanary" in text:
            facts["leakcanary"] = True
    if ext == ".xcconfig" or fn == "Package.swift":
        if "-ld_classic" in text and not facts["ld_classic"]:
            facts["ld_classic"] = f"{rel}:{_first_line(text, re.compile(r'-ld_classic'))}"
    if ext == ".plist" and "UIApplicationSceneManifest" in text:
        facts["scene_manifest"] = True
    if fn == "AndroidManifest.xml":
        facts["android_manifests"].append((rel, text))
    if ext == ".xml" and "<adaptive-icon" in text:
        facts["launcher_icons"].append((rel, text))


ANDROID_EXTS = {".kt", ".kts", ".gradle", ".xml", ".toml"}


def _finding(findings: dict, c: Check, ext: str) -> Finding:
    if c.id not in findings:
        rule = c.rule
        if isinstance(rule, dict):
            rule = rule["android" if ext in ANDROID_EXTS else "apple"]
        findings[c.id] = Finding(c.id, c.title, c.severity, rule, c.skill, c.fix)
    return findings[c.id]


# Values Android 16+ ignores on sw600dp+ screens (games exempt).
_LOCKED_ORIENTATION = re.compile(
    r'android:screenOrientation="(portrait|reversePortrait|sensorPortrait|userPortrait|'
    r'landscape|reverseLandscape|sensorLandscape|userLandscape)"')
_RESTRICTED_RESIZE = re.compile(
    r'android:resizeableActivity="false"|android:(min|max)AspectRatio="')


def _large_screen_restrictions(rel, text, add) -> None:
    """Manifest restrictions that large screens ignore (Android 16) and can't opt out of (Android 17)."""
    if 'android:appCategory="game"' in text:
        return
    rule, skill = "android-large-screen-best-practices.md", "android-adaptive-layout-pro"
    for n, line in enumerate(text.splitlines(), 1):
        loc = f"{rel}:{n}"
        if _LOCKED_ORIENTATION.search(line):
            add("android-orientation-lock", "Orientation lock (ignored on large screens since Android 16)",
                "medium", rule, skill,
                "Remove the lock and adapt the layout with window size classes.", loc)
        if _RESTRICTED_RESIZE.search(line):
            add("android-resizability-restricted",
                "Resizability or aspect-ratio limit (ignored on large screens since Android 16)",
                "medium", rule, skill,
                "Remove it; large screens and desktop windows resize the app anyway.", loc)
        if "PROPERTY_COMPAT_ALLOW_RESTRICTED_RESIZABILITY" in line:
            add("android-resizability-optout", "Large-screen opt-out property (removed in Android 17)",
                "high", rule, skill,
                "Delete the property and make the layout adaptive before targeting API 37.", loc)


_USES_PERMISSION = re.compile(r"<uses-permission[^>]*>", re.S)


def _storage_manifest(rel, text, add, kind) -> None:
    """Storage permissions Play restricts or scoped storage ignores, and unscoped Auto Backup."""
    rule, skill = "android-storage-management.md", "android-memory-storage-pro"
    for m in _USES_PERMISSION.finditer(text):
        element = m.group(0)
        loc = f"{rel}:{text.count(chr(10), 0, m.start()) + 1}"
        if "MANAGE_EXTERNAL_STORAGE" in element:
            add("android-all-files-access", "`MANAGE_EXTERNAL_STORAGE` (Play allows it only for core use cases)",
                "high", rule, skill,
                "Use MediaStore, the Photo Picker, or SAF; keep it only with a Play declaration for a qualifying app.",
                loc)
        elif re.search(r"\.(READ|WRITE)_EXTERNAL_STORAGE\b", element) and "maxSdkVersion" not in element:
            add("android-legacy-storage-permission", "Broad storage permission without maxSdkVersion",
                "medium", rule, skill,
                "Scope it to old releases with android:maxSdkVersion, or drop it for MediaStore / Photo Picker / SAF.",
                loc)
        elif re.search(r"\.READ_MEDIA_(IMAGES|VIDEO)\b", element):
            add("android-media-permission", "Broad photo/video permission (Play policy limits it)",
                "medium", rule, skill,
                "Use the Photo Picker unless broad media access is the app's core function.", loc)
    for n, line in enumerate(text.splitlines(), 1):
        if 'requestLegacyExternalStorage="true"' in line:
            add("android-legacy-storage-permission", "Broad storage permission without maxSdkVersion",
                "medium", rule, skill,
                "Remove requestLegacyExternalStorage (ignored from targetSdk 30) and migrate to scoped storage.",
                f"{rel}:{n}")
    main_manifest = "/src/" not in "/" + rel or "/src/main/" in "/" + rel
    app = re.search(r"<application\b[^>]*>", text, re.S)
    if kind == "app" and main_manifest and app and 'allowBackup="false"' not in app.group(0) and not re.search(
            r"dataExtractionRules|fullBackupContent", app.group(0)):
        add("android-backup-unscoped", "Auto Backup on with no backup rules", "low", rule, skill,
            "Add dataExtractionRules (and fullBackupContent for API 30-) excluding caches, tokens, and "
            "Keystore-encrypted files, or set allowBackup=\"false\" on purpose.",
            f"{rel}:{text.count(chr(10), 0, app.start()) + 1}")


def _structural(target, platforms, facts, findings, kind) -> None:
    def add(id_, title, sev, rule, skill, fix, loc):
        f = findings.setdefault(id_, Finding(id_, title, sev, rule, skill, fix))
        f.add(loc)

    has_xcodeproj = bool(glob.glob(os.path.join(target, "**", "*.xcodeproj"), recursive=True))
    if "apple" in platforms and has_xcodeproj:
        pbx = " ".join(_read(p) for p in glob.glob(
            os.path.join(target, "**", "*.xcodeproj", "project.pbxproj"), recursive=True))
        if "UIApplicationSceneManifest" in pbx:
            facts["scene_manifest"] = True
        if not facts["privacy_manifests"]:
            add("apple-no-privacy-manifest", "No PrivacyInfo.xcprivacy (App Store upload gate)",
                "high", "apple-testflight-deployment.md", "beta-deployment-pro",
                "Add a privacy manifest declaring required-reason APIs and collected data.",
                "(app target)")
        elif facts["uses_userdefaults"] and not any(
                "NSPrivacyAccessedAPICategoryUserDefaults" in _read(p)
                for p in facts["privacy_manifests"]):
            add("apple-privacy-userdefaults", "UserDefaults used but not declared in the privacy manifest",
                "high", "apple-testflight-deployment.md", "beta-deployment-pro",
                "Declare NSPrivacyAccessedAPICategoryUserDefaults with reason CA92.1.",
                os.path.relpath(facts["privacy_manifests"][0], target))
        if facts["privacy_manifests"]:
            manifests = " ".join(_read(p) for p in facts["privacy_manifests"])
            for key, category, title, reason in (
                    ("disk_space_api", "NSPrivacyAccessedAPICategoryDiskSpace",
                     "Disk-space API used but not declared in the privacy manifest", "E174.1"),
                    ("file_timestamp_api", "NSPrivacyAccessedAPICategoryFileTimestamp",
                     "File-timestamp API used but not declared in the privacy manifest", "C617.1")):
                if facts[key] and category not in manifests:
                    add(f"apple-privacy-{key.replace('_api', '').replace('_', '-')}", title, "high",
                        "apple-storage-management.md", "swift-memory-storage-pro",
                        f"Declare {category} (usually reason {reason}) in PrivacyInfo.xcprivacy.",
                        facts[key])
        if facts["uikit_delegate"] and not facts["swiftui_app"] and not facts["scene_manifest"]:
            add("apple-no-scene-lifecycle", "No UIScene lifecycle (apps won't launch on the iOS 27 SDK)",
                "high", "apple-adaptive-layout.md", "swift-adaptive-layout-pro",
                "Adopt UIScene: add a scene manifest and a UIWindowSceneDelegate.", "(app delegate)")

    if "apple" in platforms:
        if facts.get("ld_classic") is None and has_xcodeproj:
            for p in glob.glob(os.path.join(target, "**", "*.xcodeproj", "project.pbxproj"), recursive=True):
                if "-ld_classic" in _read(p):
                    facts["ld_classic"] = os.path.relpath(p, target).replace(os.sep, "/")
                    break
        _spm_checks(target, facts, add, kind)

    if "apple" in platforms and facts["source_files"] and not _any_file(target, ".swiftlint.yml"):
        add("apple-no-swiftlint", "No SwiftLint configuration", "low",
            "apple-linting-strategy.md", "linting-pro",
            "Add a .swiftlint.yml with the high-value opt_in_rules and run it with --strict in CI.",
            ".swiftlint.yml")

    if "android" in platforms:
        for rel, text in facts["android_manifests"]:
            if "<application" in text and "supportsRtl=\"true\"" not in text:
                add("android-no-rtl", "Manifest doesn't set android:supportsRtl=\"true\"", "low",
                    "android-localization-best-practices.md", "localization-pro",
                    "Set supportsRtl on <application> and use start/end modifiers.", rel)
            _large_screen_restrictions(rel, text, add)
            _storage_manifest(rel, text, add, kind)
        for rel, text in facts["launcher_icons"]:
            if "<monochrome" not in text:
                add("android-icon-no-monochrome", "Adaptive launcher icon has no monochrome layer", "low",
                    "android-iconography.md", "android-design-system-pro",
                    "Add a <monochrome> layer so themed icons render correctly.", rel)
        if (kind == "app" and facts["source_files"] and facts["build_scripts"]
                and facts["android_manifests"] and not facts["leakcanary"]):
            add("android-no-leakcanary", "No LeakCanary in debug builds", "low",
                "android-memory-management.md", "android-memory-storage-pro",
                "Add debugImplementation(libs.leakcanary.android) and fix the leaks it reports.",
                "(app module)")
        if facts["source_files"] and not os.path.isfile(os.path.join(target, ".editorconfig")):
            add("android-no-ktlint-config", "No .editorconfig for ktlint", "low",
                "android-linting-strategy.md", "linting-pro",
                "Add .editorconfig with ktlint_code_style and run ktlintCheck, detekt, and lintDebug in CI.",
                ".editorconfig")

    if kind == "package":
        _library_checks(target, platforms, add)

    _github_checks(target, add)

    # A library never ships to a store, so it has no regions to record.
    if kind == "app" and platforms and facts["source_files"] and not os.path.isfile(
            os.path.join(target, "docs", "compliance", "regions.md")):
        rule = ("apple-regional-compliance.md" if "apple" in platforms
                else "android-regional-compliance.md")
        add("no-compliance-register", "No regional compliance register", "low", rule,
            "store-compliance-pro",
            "Record per-region availability and requirements in docs/compliance/regions.md.",
            "docs/compliance/regions.md")


# --- Library checks (apple-library-authoring.md, android-library-authoring.md) -

_LIB_APPLE_RULE, _LIB_APPLE_SKILL = "apple-library-authoring.md", "swift-library-pro"
_LIB_ANDROID_RULE, _LIB_ANDROID_SKILL = "android-library-authoring.md", "android-library-pro"
_ANDROID_LIBRARY_PLUGIN = re.compile(r"com\.android\.library|android\.library\b|android[-_.]library\)")
_ABI_VALIDATION = re.compile(r"binary-compatibility-validator|binary\.compatibility\.validator|"
                             r"apiValidation|abiValidation")


def _ci_text(target):
    paths = []
    for pattern in (".github/workflows/*.yml", ".github/workflows/*.yaml", ".gitlab-ci.yml",
                    ".circleci/config.yml", "Makefile", "scripts/*.sh", "ci_scripts/*.sh"):
        paths += glob.glob(os.path.join(target, pattern))
    return " ".join(_read(p) for p in paths)


def _library_checks(target, platforms, add) -> None:
    """Checks for a repo whose product is a library (project_kind == 'package')."""
    ci = _ci_text(target)
    if "apple" in platforms and os.path.isfile(os.path.join(target, "Package.swift")) \
            and "diagnose-api-breaking-changes" not in ci:
        add("lib-apple-no-api-break-check", "Library CI doesn't check for breaking API changes", "medium",
            _LIB_APPLE_RULE, _LIB_APPLE_SKILL,
            "Run `swift package diagnose-api-breaking-changes <last-tag>` on a macOS runner for every PR.",
            ".github/workflows")
    if "android" not in platforms:
        return
    scripts = []
    for pattern in ("build.gradle.kts", "build.gradle"):
        for p in glob.glob(os.path.join(target, "**", pattern), recursive=True):
            rel = os.path.relpath(p, target).replace(os.sep, "/")
            if not (set(rel.split("/")[:-1]) & SKIP_DIRS):
                scripts.append((rel, _read(p)))
    root_text = " ".join(t for r, t in scripts if "/" not in r)
    root_text += _read(os.path.join(target, "build-logic", "convention", "build.gradle.kts"))
    convention = " ".join(_read(p) for p in glob.glob(
        os.path.join(target, "build-logic", "**", "*.kt"), recursive=True))
    for rel, text in scripts:
        code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("//"))
        applied = "\n".join(line for line in code.splitlines() if "apply false" not in line)
        if not _ANDROID_LIBRARY_PLUGIN.search(applied):
            continue
        if "explicitApi" not in code and "explicitApi" not in convention:
            add("lib-android-no-explicit-api", "Library module doesn't enable explicit API mode", "medium",
                _LIB_ANDROID_RULE, _LIB_ANDROID_SKILL,
                "Add `kotlin { explicitApi() }` so every public declaration is deliberate.", rel)
        if not (_ABI_VALIDATION.search(code) or _ABI_VALIDATION.search(root_text)
                or _ABI_VALIDATION.search(convention)):
            add("lib-android-no-abi-check", "Library has no ABI dump check", "medium",
                _LIB_ANDROID_RULE, _LIB_ANDROID_SKILL,
                "Apply binary-compatibility-validator (or KGP abiValidation), commit the dump, "
                "and run the check in CI.", rel)
        if re.search(r"isMinifyEnabled\s*=\s*true|minifyEnabled\s+true", code):
            add("lib-android-self-minify", "Library module minifies itself", "medium",
                _LIB_ANDROID_RULE, _LIB_ANDROID_SKILL,
                "Set isMinifyEnabled = false; ship keep rules in consumer-rules.pro for the app's R8.", rel)
        if re.search(r"defaultConfig\s*\{[^}]*\btargetSdk(Version)?\b", code):
            add("lib-android-target-sdk", "Library module sets targetSdk (deprecated for libraries)", "low",
                _LIB_ANDROID_RULE, _LIB_ANDROID_SKILL,
                "Move it to `lint { targetSdk = … }` and `testOptions { targetSdk = … }`.", rel)


# --- GitHub checks (github-actions.md, github-actions-pro, github-workflow-pro) -

_GH_RULE, _GH_SKILL = "github-actions.md", "github-workflow-pro"
_GHA_SKILL = "github-actions-pro"
# First Node 24 major of each first-party action; older majors were built for Node 20 or earlier,
# which GitHub-hosted runners dropped on 2026-09-23.
_NODE24_MAJORS = {
    "actions/checkout": 5, "actions/cache": 5, "actions/setup-java": 5, "actions/setup-node": 5,
    "actions/setup-python": 6, "actions/upload-artifact": 6, "actions/download-artifact": 6,
    "actions/github-script": 8,
}
_SWALLOWED = re.compile(r"\|\|\s*(true|:|exit\s+0)\b|;\s*exit\s+0\s*$")
_CONTINUE_ON_ERROR = re.compile(r"^\s*-?\s*continue-on-error:\s*true\b")
_EOL_NODE = re.compile(r"^\s*-?\s*node-version:\s*['\"]?v?(\d+)(?:\.\d+|\.x)*['\"]?\s*(#.*)?$")
_DEPRECATED_CMD = re.compile(r"::(set-output|save-state|set-env|add-path)\b")
_BOT_PR = re.compile(r"peter-evans/create-pull-request|\bgh\s+pr\s+create\b")
_BOT_TOKEN = re.compile(r"create-github-app-token|secrets\.(?!GITHUB_TOKEN\b)\w*(PAT|TOKEN|APP|KEY)\w*")
_MACOS_LATEST = re.compile(r"^\s*-?\s*runs-on:.*\bmacos-latest\b")
_USES = re.compile(r"^\s*-?\s*uses:\s*['\"]?([^\s'\"#]+)")
_SHA_REF = re.compile(r"@[0-9a-f]{40}$")
_FIRST_PARTY = ("actions/", "github/")
_UNTRUSTED_EXPR = re.compile(
    r"\$\{\{\s*github\.(head_ref|event\.(issue|pull_request|comment|review|review_comment|discussion"
    r"|head_commit|commits|pages|workflow_run)[\w.\[\]*]*(?<!base)\.(title|body|message|name|label|ref|email"
    r"|head_branch|default_branch|page_name))\b")
_ASSIGNMENT = re.compile(r"^\s*-?\s*[A-Za-z_][\w-]*:\s*['\"]?\$\{\{")
_PR_HEAD_CHECKOUT = re.compile(r"github\.event\.pull_request\.head\.(sha|ref)|github\.head_ref"
                               r"|refs/pull/")


def _workflow_files(target):
    out = []
    for pattern in (".github/workflows/*.yml", ".github/workflows/*.yaml"):
        for p in sorted(glob.glob(os.path.join(target, pattern))):
            out.append((os.path.relpath(p, target).replace(os.sep, "/"), _read(p)))
    return out


def _github_checks(target, add) -> None:
    """GitHub workflow and repo-hygiene checks, for repos that have a .github/ directory."""
    if not os.path.isdir(os.path.join(target, ".github")):
        return
    workflows = _workflow_files(target)
    for rel, text in workflows:
        lines = text.splitlines()
        code = [(n, l) for n, l in enumerate(lines, 1) if not l.lstrip().startswith("#")]
        for n, line in code:
            m = _USES.match(line)
            if m:
                ref = m.group(1)
                if not (ref.startswith(("./", "docker://")) or ref.startswith(_FIRST_PARTY)
                        or "@" not in ref or _SHA_REF.search(ref)):
                    add("gh-action-unpinned", "Third-party action not pinned to a commit SHA", "medium",
                        _GH_RULE, _GHA_SKILL,
                        "Pin to the full 40-character SHA with the version in a comment; let Dependabot update it.",
                        f"{rel}:{n}")
                name, _, version = ref.partition("@")
                floor = _NODE24_MAJORS.get(name)
                vm = re.match(r"v?(\d+)", version)
                if floor and vm and int(vm.group(1)) < floor:
                    add("gh-action-old-runtime", "First-party action predates its Node 24 release", "low",
                        _GH_RULE, _GHA_SKILL,
                        "Move to the Node 24 major (checkout/cache/setup-java/setup-node v5, setup-python v6, "
                        "upload/download-artifact v6, github-script v8) via Dependabot or by hand.",
                        f"{rel}:{n}")
            if _CONTINUE_ON_ERROR.match(line) or (_SWALLOWED.search(line) and not line.lstrip().startswith(
                    ("- if:", "if:"))):
                add("gh-workflow-swallowed-failure", "Step or job may never fail (continue-on-error, `|| true`)",
                    "medium", _GH_RULE, _GHA_SKILL,
                    "Remove it so the check fails on broken code, or assert the expected result in a later line; keep advisory jobs out of required checks.",
                    f"{rel}:{n}")
            em = _EOL_NODE.match(line)
            if em and int(em.group(1)) <= 20:
                add("gh-workflow-eol-node", "CI builds on an end-of-life Node.js version", "low",
                    _GH_RULE, _GHA_SKILL,
                    "Use the active LTS, or `node-version-file: .nvmrc`.", f"{rel}:{n}")
            if _DEPRECATED_CMD.search(line):
                add("gh-workflow-deprecated-command", "Deprecated workflow command (::set-output and friends)",
                    "low", _GH_RULE, _GHA_SKILL,
                    "Write to $GITHUB_OUTPUT, $GITHUB_STATE, $GITHUB_ENV, or $GITHUB_PATH instead.", f"{rel}:{n}")
            if _MACOS_LATEST.match(line):
                add("gh-workflow-macos-latest", "macOS job on `macos-latest` (image and default Xcode move)",
                    "low", _GH_RULE, _GHA_SKILL,
                    "Pin the image (`macos-15`) and select Xcode explicitly.", f"{rel}:{n}")
            if _UNTRUSTED_EXPR.search(line) and not re.match(r"^\s*-?\s*if:", line) \
                    and not (_ASSIGNMENT.match(line) and not re.match(r"^\s*-?\s*run:", line)):
                add("gh-workflow-script-injection", "Untrusted event text interpolated into a script", "high",
                    _GH_RULE, _GHA_SKILL,
                    "Pass the value through `env:` and reference \"$VAR\" in the script.", f"{rel}:{n}")
        body = "\n".join(l for _, l in code)
        if not re.search(r"^\s*permissions:", body, re.M):
            add("gh-workflow-no-permissions", "Workflow doesn't set token permissions", "medium",
                _GH_RULE, _GHA_SKILL,
                "Add top-level `permissions: contents: read` and grant more only to the jobs that need it.", rel)
        if re.search(r"\bpull_request_target\b|\bworkflow_run\b", body) and _PR_HEAD_CHECKOUT.search(body):
            add("gh-workflow-untrusted-checkout", "pull_request_target / workflow_run job checks out PR code",
                "high", _GH_RULE, _GHA_SKILL,
                "Build PR code under `pull_request`; keep privileged triggers to labeling or commenting.", rel)
        if re.search(r"^\s*runs-on:", body, re.M) and "timeout-minutes" not in body:
            add("gh-workflow-no-timeout", "Workflow jobs have no timeout-minutes (default is 6 hours)", "low",
                _GH_RULE, _GHA_SKILL,
                "Set `timeout-minutes` on every job, especially macOS ones.", rel)
        if _BOT_PR.search(body) and not _BOT_TOKEN.search(body):
            add("gh-workflow-bot-pr-no-ci", "Workflow opens PRs with GITHUB_TOKEN, so they get no CI", "low",
                _GH_RULE, _GHA_SKILL,
                "Create the PR with a GitHub App token (actions/create-github-app-token) so CI runs on it.", rel)

    def exists(*names):
        return any(os.path.isfile(os.path.join(target, n)) for n in names)

    if not (exists(".github/pull_request_template.md", ".github/PULL_REQUEST_TEMPLATE.md",
                   "pull_request_template.md", "PULL_REQUEST_TEMPLATE.md",
                   "docs/pull_request_template.md", "docs/PULL_REQUEST_TEMPLATE.md")
            or glob.glob(os.path.join(target, ".github", "PULL_REQUEST_TEMPLATE", "*.md"))):
        add("gh-no-pr-template", "No pull request template", "low", None, _GH_SKILL,
            "Add .github/pull_request_template.md (why, what changed, how tested, checklist).",
            ".github/pull_request_template.md")
    dependabot = next((os.path.join(target, n) for n in (".github/dependabot.yml", ".github/dependabot.yaml")
                       if os.path.isfile(os.path.join(target, n))), None)
    renovate = exists("renovate.json", "renovate.json5", ".renovaterc", ".renovaterc.json",
                      ".github/renovate.json", ".github/renovate.json5")
    if not dependabot and not renovate:
        add("gh-no-dependency-updates", "No Dependabot or Renovate configuration", "low", _GH_RULE, _GH_SKILL,
            "Add .github/dependabot.yml for github-actions plus swift / gradle / bundler as present.",
            ".github/dependabot.yml")
    elif dependabot and workflows and not re.search(r"package-ecosystem:\s*['\"]?github-actions",
                                                      _read(dependabot)):
        add("gh-dependabot-no-actions", "Dependabot doesn't update GitHub Actions", "low", _GH_RULE, _GH_SKILL,
            "Add a `package-ecosystem: github-actions` entry so pinned actions stay current.",
            os.path.relpath(dependabot, target).replace(os.sep, "/"))


# --- Package.swift checks (apple-spm-package-conventions.md) -----------------

_SPM_RULE = "apple-spm-package-conventions.md"
_SPM_SKILL = "swift-package-pro"
_TOOLS_VERSION = re.compile(r"^//\s*swift-tools-version:\s*(\d+)\.(\d+)", re.M)
_UNPINNED_DEP = re.compile(r"\.package\(\s*path:|\.package\([^)]*\b(branch|revision):")


def _manifests(target):
    out = []
    for p in glob.glob(os.path.join(target, "**", "Package.swift"), recursive=True):
        rel = os.path.relpath(p, target).replace(os.sep, "/")
        if set(rel.split("/")[:-1]) & SKIP_DIRS:
            continue
        out.append((rel, _read(p)))
    return sorted(out)


def _git_tracks(target, rel):
    import subprocess
    try:
        r = subprocess.run(["git", "-C", target, "ls-files", "--error-unmatch", rel],
                           capture_output=True, timeout=10)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _gitignore_lines(target):
    return {line.strip() for line in _read(os.path.join(target, ".gitignore")).splitlines()}


def _spm_checks(target, facts, add, kind) -> None:
    manifests = _manifests(target)
    for rel, text in manifests:
        code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("//"))
        tools = _TOOLS_VERSION.search(text)
        if not re.search(r"swiftLanguageMode|swiftLanguageVersions|swiftLanguageModes", code) \
                and not (tools and int(tools.group(1)) >= 6):
            add("spm-no-language-mode", "Package.swift doesn't pin a Swift language mode", "medium",
                _SPM_RULE, _SPM_SKILL,
                "Use tools 6.0+ and put `.swiftLanguageMode(.v6)` in shared settings for every target.", rel)
        if not re.search(r"\bplatforms\s*:", code):
            add("spm-no-platforms", "Package.swift doesn't declare `platforms:`", "medium",
                _SPM_RULE, _SPM_SKILL,
                "Declare the minimum OS versions you support, e.g. `.iOS(.v17), .macOS(.v14)`.", rel)
        if kind == "package":
            if ".unsafeFlags(" in code:
                add("spm-unsafe-flags", "`.unsafeFlags` in a library manifest (consumers can't depend on it)",
                    "high", _SPM_RULE, _SPM_SKILL,
                    "Replace with a SwiftSetting (`.treatAllWarnings(as: .error)`, `.define`, "
                    "`.enableUpcomingFeature`), or move the flag to the app.", rel)
            if _UNPINNED_DEP.search(code):
                add("spm-unpinned-dependency", "Library depends on a `path:`, `branch:`, or `revision:` package",
                    "medium", _SPM_RULE, _SPM_SKILL,
                    "Depend on tagged versions (`from:` or `exact:`) before releasing.", rel)
            if "SwiftLintBuildToolPlugin" in code and not re.search(r"ProcessInfo\.processInfo\.environment", code):
                add("spm-lint-plugin-inherited", "SwiftLint build plugin runs in every consumer's build",
                    "medium", _SPM_RULE, _SPM_SKILL,
                    "Gate the plugin behind an environment variable in the manifest, or lint in a CI step "
                    "(`swiftlint lint --strict`) instead.", rel)
    if facts.get("ld_classic"):
        add("build-ld-classic", "`-ld_classic` is no longer accepted (removed in Xcode 27)", "high",
            _SPM_RULE, None, "Remove `-ld_classic` from linker flags; the modern linker is the only one.",
            facts["ld_classic"])
    if facts.get("implementation_only") and any(
            "InternalImportsByDefault" in text for _, text in manifests):
        add("spm-implementation-only", "`@_implementationOnly import` alongside InternalImportsByDefault",
            "low", _SPM_RULE, _SPM_SKILL,
            "Use a plain (internal) `import`; InternalImportsByDefault replaces `@_implementationOnly`.",
            facts["implementation_only"])
    if not manifests:
        return
    root_resolved = os.path.isfile(os.path.join(target, "Package.resolved"))
    if kind == "package" and root_resolved and _git_tracks(target, "Package.resolved"):
        add("spm-library-resolved-tracked", "Library commits Package.resolved", "low",
            _SPM_RULE, _SPM_SKILL,
            "git rm --cached Package.resolved and ignore it; consumers resolve their own versions.",
            "Package.resolved")
    if kind == "app" and "Package.resolved" in _gitignore_lines(target):
        add("spm-app-resolved-ignored", "App ignores Package.resolved (builds aren't reproducible)", "low",
            _SPM_RULE, _SPM_SKILL,
            "Remove `Package.resolved` from .gitignore and commit it.", ".gitignore")


def _read(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            return fh.read(MAX_READ_BYTES)
    except OSError:
        return ""


def _any_file(target: str, name: str) -> bool:
    for root, dirs, files in os.walk(target):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        if name in files:
            return True
        if os.path.relpath(root, target).count(os.sep) >= 2:
            dirs[:] = []
    return False


def bundle_status(target, rec, bundle_commit):
    """Return (status dict, list of findings) for the install itself."""
    state = rec["state"]
    status = {"state": state, "installed_commit": None, "current_commit": bundle_commit,
              "up_to_date": None, "action": rec["action"], "command": rec["command"],
              "preview_command": rec["preview_command"]}
    out = []
    if state == "managed":
        try:
            with open(os.path.join(target, ".claude", ".appbootstrap-manifest.json")) as fh:
                status["installed_commit"] = json.load(fh).get("bundle_commit")
        except (OSError, ValueError):
            pass
        known = bundle_commit != "unknown" and status["installed_commit"] not in (None, "unknown")
        status["up_to_date"] = (status["installed_commit"] == bundle_commit) if known else None
        if status["up_to_date"] is False or rec["notes"]:
            f = Finding("bundle-outdated", "Installed bundle is behind the current bundle", "medium",
                        None, None, "Preview, then apply: " + rec["command_str"])
            f.add(".claude/.appbootstrap-manifest.json")
            out.append(f)
    elif state in ("fresh", "unmanaged"):
        f = Finding("bundle-not-installed", "AppBootstrapAI isn't installed (or has no manifest)",
                    "medium", None, None, "Preview, then apply: " + rec["command_str"])
        f.add("(repo root)")
        out.append(f)
    return status, out


# Deep reviews worth running even when no grep fires: the judgment-heavy areas.
BASELINE_SKILLS = {
    "apple": ["swiftui-pro", "swift-concurrency-pro", "swift-accessibility-pro", "swift-testing-pro"],
    "android": ["android-compose-pro", "android-coroutines-pro", "android-accessibility-pro"],
}
NEW_PROJECT_SKILLS = {
    "apple": ["swift-modularization-pro", "swift-design-system-pro"],
    "android": ["android-modularization-pro", "android-design-system-pro"],
}
# Libraries: API surface, manifest, and docs matter more than app scaffolding.
PACKAGE_SKILLS = {
    "apple": ["swift-library-pro", "swift-package-pro", "swift-concurrency-pro", "swift-testing-pro", "swift-docc-pro"],
    "android": ["android-library-pro", "android-gradle-architecture-pro", "android-coroutines-pro", "r8-shrink-pro"],
}


# Lives in recommend.py so `recommend` can suggest the `library` category.
project_kind = recommend.project_kind


def load_baseline(path):
    """Return {(id, file): {"count": n, "reason": str}} from a baseline file."""
    try:
        with open(path) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    out = {}
    for e in data.get("entries", []):
        if e.get("id") and e.get("file") is not None:
            out[(e["id"], e["file"])] = {"count": int(e.get("count", 1)),
                                         "reason": e.get("reason", "")}
    return out


def apply_baseline(ordered, baseline):
    """Subtract accepted counts per (id, file). Returns (active, baselined, stale)."""
    active, accepted, used = [], [], set()
    for f in ordered:
        if f.id in UNBASELINABLE or not baseline:
            active.append(f)
            continue
        new_locs, suppressed = [], 0
        per_file = _per_file(f)
        for file, cur in per_file.items():
            entry = baseline.get((f.id, file))
            if entry:
                used.add((f.id, file))
            allowed = min(cur, entry["count"]) if entry else 0
            suppressed += allowed
            if cur > allowed:
                # Lines move, so a file over its count reports all its locations.
                new_locs += [loc for loc in f.all_locations if _loc_file(loc) == file]
        if suppressed:
            accepted.append({"id": f.id, "severity": f.severity, "title": f.title,
                             "count": suppressed})
        if new_locs:
            f.baselined = suppressed
            f.count -= suppressed
            f.all_locations = new_locs
            f.locations = new_locs[:MAX_LOCATIONS]
            active.append(f)
    stale = [{"id": k[0], "file": k[1]} for k in baseline if k not in used]
    return active, accepted, stale


def write_baseline(path, ordered, previous, reason):
    entries = []
    for f in ordered:
        if f.id in UNBASELINABLE:
            continue
        for file, count in sorted(_per_file(f).items()):
            prior = previous.get((f.id, file), {}).get("reason", "")
            entries.append({"id": f.id, "file": file, "count": count,
                            "reason": prior or reason})
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w") as fh:
        json.dump({"schema_version": 1,
                   "note": "Accepted AppBootstrapAI audit findings. Give every entry a reason; "
                           "delete entries as you fix them.",
                   "entries": entries}, fh, indent=2)
        fh.write("\n")
    return entries


def build(target, bundle, bundle_commit, recommended, all_cats,
          baseline_path=None, write_baseline_reason=None, install_check=True,
          steering_only=False, topic=None):
    target = os.path.abspath(target)
    rec = recommend.build(target, recommended, all_cats, os.path.join(bundle, "install.sh"))
    platform = rec["platform"] or ""
    platforms = {"apple", "android"} if platform in ("both", "") else {platform}
    kind = project_kind(target) if os.path.isdir(target) else "app"

    findings: dict = {}
    scan = os.path.isdir(target) and not steering_only
    facts = scan_sources(target, platforms, findings) if scan else {"source_files": 0}
    if scan:
        # Project-shape checks need to know the platform; skip them when it's unknown.
        _structural(target, platforms if platform else set(), facts, findings, kind)
    steering_summary = None
    if os.path.isdir(target) and not topic:
        s_findings, steering_summary = steering.run(
            target, bundle, platforms if platform else set(), _manifest_files(target), SECRET_PATTERN)
        for sf in s_findings:
            f = Finding(sf["id"], sf["title"], sf["severity"], sf["rule"], None, sf["fix"])
            for loc in sf["locations"]:
                f.add(loc)
            findings[f.id] = f
    status, bundle_findings = bundle_status(target, rec, bundle_commit)
    if not install_check or steering_only or topic:
        bundle_findings = []
    topic_info = _topic_info(topic, platforms, bundle) if topic else None
    if topic_info:
        findings = {k: f for k, f in findings.items() if _in_topic(topic, f.rule, f.skill)}
        topic_ids = set(findings) | {
            c.id for c in CHECKS
            if any(_in_topic(topic, r, c.skill)
                   for r in (c.rule.values() if isinstance(c.rule, dict) else [c.rule]))}

    installed_paths = _installed_paths(target)
    ordered = bundle_findings + sorted(findings.values(),
                                       key=lambda f: (SEV_RANK[f.severity], -f.count, f.id))
    mode = "steering" if steering_only else ("new" if facts["source_files"] < 10 else "existing")

    baseline_info = None
    if baseline_path:
        previous = load_baseline(baseline_path)
        if write_baseline_reason is not None:
            entries = write_baseline(baseline_path, ordered, previous, write_baseline_reason)
            previous = load_baseline(baseline_path)
            baseline_info = {"written": True, "entries_written": len(entries)}
        ordered, accepted, stale = apply_baseline(ordered, previous)
        if topic_info:
            # Other topics' entries weren't checked, so they aren't stale.
            stale = [s for s in stale if s["id"] in topic_ids]
        if previous or baseline_info:
            baseline_info = dict(baseline_info or {}, **{
                "path": baseline_path,
                "entries": len(previous),
                "missing_reason": sum(1 for e in previous.values() if not e["reason"].strip()),
                "suppressed": accepted,
                "stale": stale,
            })

    checks = [_finding_json(f, bundle, installed_paths) for f in ordered]
    skills = [] if steering_only else _skill_plan(ordered, platforms, mode, kind, bundle, topic_info)
    summary = {s: sum(1 for f in ordered if f.severity == s) for s in SEVERITIES}

    return {
        "target": target,
        "bundle": bundle,
        "mode": mode,
        "kind": kind,
        "platform": platform or None,
        "source_files": facts["source_files"],
        "install": status,
        "summary": summary,
        "findings": checks,
        "skills_to_run": skills,
        "topic": topic_info,
        "steering": steering_summary,
        "baseline": baseline_info,
        "playbook": os.path.join(bundle, "playbooks",
                                 "sync-and-audit.md" if install_check else "audit.md"),
    }


def _manifest_files(target):
    try:
        with open(os.path.join(target, ".claude", ".appbootstrap-manifest.json")) as fh:
            return [e for e in json.load(fh).get("files", []) if isinstance(e, dict)]
    except (OSError, ValueError):
        return []


def _installed_paths(target):
    return [e.get("path", "") for e in _manifest_files(target)]


def _finding_json(f: Finding, bundle, installed_paths):
    d = {"id": f.id, "severity": f.severity, "title": f.title, "count": f.count,
         "locations": f.locations, "fix": f.fix, "rule": f.rule, "skill": f.skill,
         "baselined": f.baselined}
    if f.rule:
        stem = os.path.splitext(f.rule)[0]
        d["rule_path"] = os.path.join(bundle, ".claude", "rules", f.rule)
        d["rule_installed"] = any(stem in p for p in installed_paths)
    if f.skill:
        d["skill_path"] = os.path.join(bundle, ".claude", "skills", f.skill, "SKILL.md")
    return d


def _in_topic(name, rule, skill):
    """A finding belongs to a topic through its rule, or through its skill
    unless another topic owns both (memory and storage share one skill)."""
    topics = load_topics()

    def lists(spec, key, value):
        return any(value in v for v in spec[key].values())

    spec = topics[name]
    if rule and lists(spec, "rules", rule):
        return True
    if not skill or not lists(spec, "skills", skill):
        return False
    return not any(lists(s, "rules", rule) and lists(s, "skills", skill)
                   for n, s in topics.items() if n != name and rule)


def _topic_info(name, platforms, bundle):
    """The rules and skills for one audit topic, limited to the repo's platforms."""
    spec = load_topics()[name]
    keys = sorted(platforms) + ["shared"]
    rules = [r for p in keys for r in spec["rules"].get(p, [])]
    skills = [s for p in keys for s in spec["skills"].get(p, [])]
    return {
        "name": name,
        "description": spec["description"],
        "rules": rules,
        "skills": skills,
        "rule_paths": [os.path.join(bundle, ".claude", "rules", r) for r in rules],
        "skill_paths": [os.path.join(bundle, ".claude", "skills", s, "SKILL.md") for s in skills],
    }


def _skill_plan(ordered, platforms, mode, kind, bundle, topic_info=None):
    plan, seen = [], set()
    allowed = set(topic_info["skills"]) if topic_info else None

    def add(name, reason, files):
        path = os.path.join(bundle, ".claude", "skills", name, "SKILL.md")
        if name in seen or not os.path.isfile(path) or (allowed is not None and name not in allowed):
            return
        seen.add(name)
        plan.append({"skill": name, "skill_path": path, "reason": reason, "files": files})

    for f in ordered:
        if f.skill:
            add(f.skill, f"{f.severity}: {f.title}", f.locations)
    if topic_info:
        for name in topic_info["skills"]:
            add(name, f"{topic_info['name']} review", [])
        return plan
    if kind == "package":
        extra, label = PACKAGE_SKILLS, "baseline deep review (library)"
    elif mode == "new":
        extra, label = NEW_PROJECT_SKILLS, "set up the foundation (new project)"
    else:
        extra, label = BASELINE_SKILLS, "baseline deep review"
    for p in sorted(platforms):
        for name in extra.get(p, []):
            add(name, label, [])
    if platforms == {"apple", "android"}:
        add("cross-platform-parity-pro", "two platforms: check drift", [])
    return plan


def render_human(r) -> str:
    out = [f"==> AppBootstrapAI audit — {r['target']}",
           f"    mode:      {r['mode']} ({r['source_files']} source files), {r['kind']}",
           f"    platform:  {r['platform'] or 'unknown'}",
           f"    install:   {r['install']['state']}"
           + ("" if r["install"]["up_to_date"] is None
              else ("  (up to date)" if r["install"]["up_to_date"] else "  (upgrade available)")),
           *([f"    topic:     {r['topic']['name']} ({', '.join(r['topic']['rules'])})"] if r.get("topic") else []),
           "    findings:  " + ", ".join(f"{r['summary'][s]} {s}" for s in SEVERITIES), ""]
    for f in r["findings"]:
        tag = f"[{f['severity']}]"
        extra = f" new (+{f['baselined']} in baseline)" if f.get("baselined") else ""
        out.append(f"  {tag:<9}{f['title']}  ×{f['count']}{extra}")
        for loc in f["locations"]:
            out.append(f"             {loc}")
        if f["count"] + f.get("baselined", 0) > len(f["locations"]) and not f.get("baselined"):
            out.append(f"             … {f['count'] - len(f['locations'])} more")
        ref = " · ".join(x for x in (f.get("rule"), f.get("skill")) if x)
        out.append(f"             fix: {f['fix']}" + (f"  ({ref})" if ref else ""))
    b = r.get("baseline")
    if b:
        if b.get("written"):
            out += ["", f"  Wrote {b['entries_written']} baseline entries to {b['path']}."]
        hidden = sum(a["count"] for a in b["suppressed"])
        out += ["", f"  Baseline: {b['entries']} entries, {hidden} accepted occurrence(s) hidden"
                    f" ({b['path']})"]
        if b["missing_reason"]:
            out.append(f"    {b['missing_reason']} entr{'y has' if b['missing_reason'] == 1 else 'ies have'}"
                       " no reason: add one, or fix the code and delete the entry.")
        if b["stale"]:
            out.append(f"    {len(b['stale'])} entr{'y is' if len(b['stale']) == 1 else 'ies are'}"
                       " fixed: re-run with --write-baseline to drop them.")
    st = r.get("steering")
    if st:
        own = [f for f in st["files"] if f["owner"] == "project" and f["kind"] != "config"]
        cost = ", ".join(f"{a} ~{t}" for a, t in sorted(st["always_loaded_tokens_est"].items()))
        out += ["", f"  AI steering: {st['project_files']} project file(s), {st['bundle_files']} from the bundle;"
                    f" agents: {', '.join(st['agents']) or 'none'}",
                f"    always-loaded tokens per agent (est.): {cost or 'none'}"]
        for f in own[:12]:
            out.append(f"    - {f['path']:<44} {f['agent']:<10} {f['kind']:<10} {f['lines']} lines")
        if len(own) > 12:
            out.append(f"    … {len(own) - 12} more")
        out.append(f"    review guide: {st['rule_path']}")
    if r["skills_to_run"]:
        out += ["", "  Deep reviews to run (load each SKILL.md and review the listed files):"]
        for s in r["skills_to_run"]:
            out.append(f"    - {s['skill']:<28} {s['reason']}")
    out += ["", f"  Agent workflow: {r['playbook']}"]
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Audit a repo against the AppBootstrapAI bundle.")
    ap.add_argument("--target", default=".")
    ap.add_argument("--bundle", required=True)
    ap.add_argument("--bundle-commit", default="unknown")
    ap.add_argument("--recommended", default="")
    ap.add_argument("--all", default="")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--fail-on", choices=SEVERITIES)
    ap.add_argument("--baseline", help=f"baseline file (default: <target>/{DEFAULT_BASELINE})")
    ap.add_argument("--no-baseline", action="store_true", help="report every finding")
    ap.add_argument("--write-baseline", action="store_true",
                    help="accept all current findings into the baseline")
    ap.add_argument("--baseline-reason", default="",
                    help="reason recorded on new baseline entries")
    ap.add_argument("--no-install-check", action="store_true",
                    help="skip the bundle install-state findings (audit without adopting)")
    ap.add_argument("--steering-only", action="store_true",
                    help="check only the repo's AI steering files, not its code")
    ap.add_argument("--topic", choices=sorted(load_topics()),
                    help="audit one area only (findings, deep reviews, and files to read)")
    args = ap.parse_args(argv)
    if args.topic and (args.steering_only or args.write_baseline):
        print("error: --topic can't be combined with --steering-only or --write-baseline",
              file=sys.stderr)
        return 1

    if not os.path.isdir(args.target):
        print(f"error: target directory does not exist: {args.target}", file=sys.stderr)
        return 1
    baseline_path = None
    if not args.no_baseline:
        baseline_path = os.path.abspath(args.baseline or os.path.join(args.target, DEFAULT_BASELINE))
    r = build(args.target, os.path.abspath(args.bundle), args.bundle_commit,
              args.recommended.split(), args.all.split(), baseline_path,
              args.baseline_reason if args.write_baseline else None,
              install_check=not args.no_install_check, steering_only=args.steering_only,
              topic=args.topic)
    print(json.dumps(r, indent=2) if args.json else render_human(r))
    if args.fail_on:
        limit = SEV_RANK[args.fail_on]
        if any(SEV_RANK[f["severity"]] <= limit for f in r["findings"]):
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
