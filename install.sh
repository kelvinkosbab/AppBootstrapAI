#!/usr/bin/env bash
# AppBootstrapAI installer — see lib/help.txt for the full --help text.
# Architecture: install.sh is the CLI dispatcher; the modes live in lib/.
#
#   lib/help.txt           — full --help documentation (this file's head comment used to be here)
#   lib/predicates.sh      — file_category, should_install_*, sha256_file, concat helpers
#   lib/detect_platform.sh — --platform auto-detection from TARGET dir signals
#   lib/list_modes.sh      — --list and --list-mcps handlers
#   lib/upgrade_mode.sh    — bash wrapper for --upgrade (calls lib/upgrade.py)
#   lib/install_mode.sh    — the install path (skills, rules, agents, gitignore, manifest)
#   lib/install_mcps.sh    — --with-mcps install merge (calls lib/mcp_merge.py)
#   lib/upgrade.py         — Python: upgrade plan/apply executor
#   lib/uninstall.py       — Python: --uninstall executor
#   lib/mcp_merge.py       — Python: MCP merge into settings.local.json
#   lib/inherit_selection.py — Python: read selection fields from a manifest
#   lib/recommend.py       — Python: `recommend` analyzer
#   lib/audit.py           — Python: `audit` health check (builds on recommend.py)


set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MCP_RECIPES_DIR="$SCRIPT_DIR/mcp-recipes"
TARGET="."
TARGET_SET="false"
# Empty PLATFORM = auto-detect from TARGET dir after arg parsing.
# Explicit --platform <value> sets it and bypasses detection.
PLATFORM=""
APPLE_LANG="swift"
# Which Apple sub-platforms you target (ios/macos/tvos/watchos/visionos). Only
# meaningful when Apple is in scope. Empty → the lean default (all except
# visionOS); see resolve_apple_platforms. visionOS is the one platform-specific
# rule, kept in sync with the `spatial` feature category below.
APPLE_PLATFORMS_INPUT=""
# Which Android form factors you target (phone/tablet/wear/tv/auto). Only
# meaningful when Android is in scope. No Android rule is form-factor-specific
# today, so this is recorded for the manifest + a forward-looking framework —
# it doesn't change what installs. Empty → the default (phone,tablet).
ANDROID_PLATFORMS_INPUT=""
FEATURES_INPUT="recommended"
WITH_MCPS=""
AGENTS_INPUT="claude"
ACTION="install"
DRY_RUN="false"
# shellcheck disable=SC2034   # read by lib/list_modes.sh (--list --json branch)
JSON_OUTPUT="false"
# Phase 3 upgrade-apply flags. Each requires --upgrade + --apply (validated below).
APPLY="false"
FORCE_CONFLICTS="false"
PRUNE="false"
MIGRATE_MANIFEST="false"
# Phase 5b uninstall flags.
PURGE="false"
KEEP_MCPS="false"
# Phase 8 entry-experience flags.
NEW_PROJECT="false"     # --new: create TARGET (and parents) + git init if missing
FORCE="false"           # --force: allow re-install over an already-managed target
INTERACTIVE="false"     # -i / --interactive: prompt-driven create/adopt/update flow
FAIL_ON=""              # audit --fail-on high|medium|low: exit 2 at/above that severity
BASELINE_PATH=""        # audit --baseline PATH (default: .claude/appbootstrap-audit-baseline.json)
NO_BASELINE="false"     # audit --no-baseline: report every finding
NO_INSTALL_CHECK="false" # audit --no-install-check: audit only, skip "not installed / outdated"
STEERING_ONLY="false"   # audit --steering-only: check only the repo's AI steering files
AUDIT_TOPIC=""          # audit --topic NAME: one area only (lib/topics.json)
WRITE_BASELINE="false"  # audit --write-baseline: accept current findings
BASELINE_REASON=""      # audit --baseline-reason TEXT: reason on new baseline entries

# Track whether the user explicitly passed each flag. Used by --upgrade to
# inherit selection from the manifest when the user didn't override.
APPLE_LANG_EXPLICIT="false"
APPLE_PLATFORMS_EXPLICIT="false"
ANDROID_PLATFORMS_EXPLICIT="false"
FEATURES_EXPLICIT="false"
AGENTS_EXPLICIT="false"

# --- Argument parsing ---------------------------------------------------------

# need_value "$@" — call with the flag still in $1. Fails with a clear message
# when a value-taking flag is last on the line or followed by another flag.
need_value() {
    if [[ $# -lt 2 || -z "$2" || "$2" == --* ]]; then
        echo "error: $1 needs a value (see ./install.sh help)" >&2
        exit 1
    fi
}

# Subcommand verbs (optional, backward-compatible). If the first argument is a
# bare verb matching a known command, consume it and set the action; the rest of
# the line is parsed exactly as before. The legacy flag forms (--upgrade /
# --uninstall / --list / --list-mcps / -i) still work, so the MCP server, CI, and
# downstream callers are unaffected. None of the verbs start with '-', so flag
# arguments (e.g. --upgrade, --help) never match a verb case and fall through to
# the flag loop. A directory whose name collides with a verb can still be
# targeted via an explicit path (./upgrade) or the equivalent --flag form.
if [[ $# -gt 0 ]]; then
    case "$1" in
        install)   ACTION="install";   shift ;;
        upgrade)   ACTION="upgrade";   shift ;;
        uninstall) ACTION="uninstall"; shift ;;
        recommend) ACTION="recommend"; shift ;;
        audit)     ACTION="audit";     shift ;;
        list)      ACTION="list";      shift ;;
        list-mcps) ACTION="list-mcps"; shift ;;
        setup)     INTERACTIVE="true"; shift ;;
        help)      cat "$SCRIPT_DIR/lib/help.txt"; exit 0 ;;
    esac
fi

while [[ $# -gt 0 ]]; do
    case "$1" in
        --platform)
            need_value "$@"
            PLATFORM="$2"
            shift 2
            ;;
        --apple-language)
            need_value "$@"
            APPLE_LANG="$2"
            APPLE_LANG_EXPLICIT="true"
            shift 2
            ;;
        --apple-platforms)
            need_value "$@"
            APPLE_PLATFORMS_INPUT="$2"
            APPLE_PLATFORMS_EXPLICIT="true"
            shift 2
            ;;
        --android-platforms)
            need_value "$@"
            ANDROID_PLATFORMS_INPUT="$2"
            ANDROID_PLATFORMS_EXPLICIT="true"
            shift 2
            ;;
        --features)
            need_value "$@"
            FEATURES_INPUT="$2"
            FEATURES_EXPLICIT="true"
            shift 2
            ;;
        --list)
            ACTION="list"
            shift
            ;;
        --list-mcps)
            ACTION="list-mcps"
            shift
            ;;
        --upgrade)
            ACTION="upgrade"
            shift
            ;;
        --uninstall)
            ACTION="uninstall"
            shift
            ;;
        --recommend)
            ACTION="recommend"
            shift
            ;;
        --audit)
            ACTION="audit"
            shift
            ;;
        --fail-on)
            need_value "$@"
            FAIL_ON="$2"
            shift 2
            ;;
        --baseline)
            need_value "$@"
            BASELINE_PATH="$2"
            shift 2
            ;;
        --no-baseline)
            NO_BASELINE="true"
            shift
            ;;
        --no-install-check)
            NO_INSTALL_CHECK="true"
            shift
            ;;
        --steering-only)
            STEERING_ONLY="true"
            shift
            ;;
        --topic)
            need_value "$@"
            AUDIT_TOPIC="$2"
            shift 2
            ;;
        --write-baseline)
            WRITE_BASELINE="true"
            shift
            ;;
        --baseline-reason)
            need_value "$@"
            BASELINE_REASON="$2"
            shift 2
            ;;
        --new)
            NEW_PROJECT="true"
            shift
            ;;
        --force)
            FORCE="true"
            shift
            ;;
        -i|--interactive)
            INTERACTIVE="true"
            shift
            ;;
        --purge)
            PURGE="true"
            shift
            ;;
        --keep-mcps)
            KEEP_MCPS="true"
            shift
            ;;
        --apply)
            APPLY="true"
            shift
            ;;
        --force-conflicts)
            FORCE_CONFLICTS="true"
            shift
            ;;
        --prune)
            PRUNE="true"
            shift
            ;;
        --migrate-manifest)
            MIGRATE_MANIFEST="true"
            shift
            ;;
        --with-mcps)
            need_value "$@"
            WITH_MCPS="$2"
            shift 2
            ;;
        --agents|--agent)
            need_value "$@"
            AGENTS_INPUT="$2"
            AGENTS_EXPLICIT="true"
            shift 2
            ;;
        --dry-run)
            DRY_RUN="true"
            shift
            ;;
        --json)
            # shellcheck disable=SC2034   # read by lib/list_modes.sh (--list --json branch)
            JSON_OUTPUT="true"
            shift
            ;;
        -h|--help)
            cat "$SCRIPT_DIR/lib/help.txt"
            exit 0
            ;;
        -*)
            echo "error: unknown option: $1 (see ./install.sh help)" >&2
            exit 1
            ;;
        *)
            if [[ "$TARGET_SET" == "true" ]]; then
                echo "error: unexpected argument: $1 (target is already $TARGET)" >&2
                exit 1
            fi
            TARGET="$1"
            TARGET_SET="true"
            shift
            ;;
    esac
done

# --- Phase 3 / 5b flag validation ---------------------------------------------
# --apply only combines with --upgrade.
if [[ "$APPLY" == "true" && "$ACTION" != "upgrade" ]]; then
    echo "error: --apply requires --upgrade" >&2
    exit 1
fi
# --force-conflicts is meaningful under --upgrade --apply OR --uninstall (where it
# means "delete user-edited files anyway"). Reject otherwise.
if [[ "$FORCE_CONFLICTS" == "true" && "$APPLY" != "true" && "$ACTION" != "uninstall" ]]; then
    echo "error: --force-conflicts requires --upgrade --apply or --uninstall" >&2
    exit 1
fi
if [[ "$PRUNE" == "true" && "$APPLY" != "true" ]]; then
    echo "error: --prune requires --upgrade --apply" >&2
    exit 1
fi
if [[ "$MIGRATE_MANIFEST" == "true" && "$APPLY" != "true" ]]; then
    echo "error: --migrate-manifest requires --upgrade --apply" >&2
    exit 1
fi
if [[ "$PURGE" == "true" && "$ACTION" != "uninstall" ]]; then
    echo "error: --purge requires --uninstall" >&2
    exit 1
fi
if [[ "$KEEP_MCPS" == "true" && "$ACTION" != "uninstall" ]]; then
    echo "error: --keep-mcps requires --uninstall" >&2
    exit 1
fi
if [[ -n "$FAIL_ON" ]]; then
    if [[ "$ACTION" != "audit" ]]; then
        echo "error: --fail-on requires audit" >&2
        exit 1
    fi
    case "$FAIL_ON" in
        high|medium|low) ;;
        *) echo "error: --fail-on must be high, medium, or low (got: $FAIL_ON)" >&2; exit 1 ;;
    esac
fi
if [[ "$NO_INSTALL_CHECK" == "true" && "$ACTION" != "audit" ]]; then
    echo "error: --no-install-check requires audit" >&2
    exit 1
fi
if [[ -n "$AUDIT_TOPIC" && "$ACTION" != "audit" ]]; then
    echo "error: --topic requires audit" >&2
    exit 1
fi
if [[ "$STEERING_ONLY" == "true" && "$ACTION" != "audit" ]]; then
    echo "error: --steering-only requires audit" >&2
    exit 1
fi
if [[ -n "$BASELINE_PATH" || "$NO_BASELINE" == "true" || "$WRITE_BASELINE" == "true" || -n "$BASELINE_REASON" ]]; then
    if [[ "$ACTION" != "audit" ]]; then
        echo "error: --baseline, --no-baseline, --write-baseline, and --baseline-reason require audit" >&2
        exit 1
    fi
    if [[ "$NO_BASELINE" == "true" && ( "$WRITE_BASELINE" == "true" || -n "$BASELINE_PATH" ) ]]; then
        echo "error: --no-baseline can't be combined with --baseline or --write-baseline" >&2
        exit 1
    fi
    if [[ -n "$BASELINE_REASON" && "$WRITE_BASELINE" != "true" ]]; then
        echo "error: --baseline-reason requires --write-baseline" >&2
        exit 1
    fi
fi
# --new / --force are install-only. (Interactive may set ACTION=upgrade later;
# that path manages its own target creation, so these stay install-scoped.)
if [[ "$NEW_PROJECT" == "true" && "$ACTION" != "install" ]]; then
    echo "error: --new only applies to install (drop --upgrade/--uninstall/--list)" >&2
    exit 1
fi
if [[ "$FORCE" == "true" && "$ACTION" != "install" ]]; then
    echo "error: --force only applies to install (re-install over a managed target)" >&2
    exit 1
fi

# --- Interactive guided flow --------------------------------------------------
# Runs here (after arg parsing, before upgrade-inherit / autodetect / resolution)
# so the answers it gathers — including an `update` choice that sets ACTION=upgrade
# — feed the normal pipeline exactly as flags would. It only mutates selection
# globals; the real work happens in the dispatch below.
if [[ "$INTERACTIVE" == "true" ]]; then
    # shellcheck source=lib/interactive.sh
    source "$SCRIPT_DIR/lib/interactive.sh"
    run_interactive
fi

# --- Agents catalog + resolver -----------------------------------------------
# Defined here (before upgrade-inherit) because upgrade-inherit needs to call
# resolve_agents() on the manifest-recorded agents_input. The SELECTED_AGENTS
# value and validation happen later in the script alongside --features.
ALL_AGENTS="claude copilot cursor gemini codex kiro android-studio"

resolve_agents() {
    local input="$1"
    local out="" token expanded a
    for token in $(echo "$input" | tr ',' ' '); do
        case "$token" in
            all)    expanded="$ALL_AGENTS" ;;
            *)      expanded="$token" ;;
        esac
        for a in $expanded; do
            # De-dupe.
            case " $out " in
                *" $a "*) ;;
                *) out="$out $a" ;;
            esac
        done
    done
    echo "${out# }"
}

# --- Upgrade: inherit selection from manifest --------------------------------
#
# For --upgrade, default the selection flags to what was recorded at install
# time (so re-running `./install.sh /target --upgrade` Just Works without the
# user having to remember every flag). Explicit flags on this invocation still
# win — that's how users opt into new feature categories at upgrade time.

# shellcheck disable=SC2034   # read by lib/upgrade_mode.sh's plan header
UPGRADE_INHERITED_FROM_MANIFEST="false"
if [[ "$ACTION" == "upgrade" ]]; then
    upgrade_manifest_path="${TARGET}/.claude/.appbootstrap-manifest.json"
    if [[ -f "$upgrade_manifest_path" ]]; then
        # Read selection fields; tolerant of v1 manifests (which still have the
        # same selection shape, just no per-file hashes). See lib/inherit_selection.py.
        if inherited="$(python3 "$SCRIPT_DIR/lib/inherit_selection.py" "$upgrade_manifest_path" 2>/dev/null)"; then
            IFS='|' read -r m_platform m_apple m_features m_agents m_appleplatforms m_androidplatforms <<<"$inherited"
            if [[ -z "$PLATFORM" && -n "$m_platform" ]]; then
                PLATFORM="$m_platform"
                # shellcheck disable=SC2034   # read by lib/upgrade_mode.sh
                UPGRADE_INHERITED_FROM_MANIFEST="true"
            fi
            if [[ "$APPLE_LANG_EXPLICIT" != "true" && -n "$m_apple" ]]; then
                APPLE_LANG="$m_apple"
                # shellcheck disable=SC2034
                UPGRADE_INHERITED_FROM_MANIFEST="true"
            fi
            if [[ "$FEATURES_EXPLICIT" != "true" && -n "$m_features" ]]; then
                FEATURES_INPUT="$m_features"
                # shellcheck disable=SC2034
                UPGRADE_INHERITED_FROM_MANIFEST="true"
            fi
            if [[ "$AGENTS_EXPLICIT" != "true" && -n "$m_agents" ]]; then
                AGENTS_INPUT="$m_agents"
                # Re-resolve SELECTED_AGENTS from the inherited value.
                SELECTED_AGENTS="$(resolve_agents "$AGENTS_INPUT")"
                # shellcheck disable=SC2034
                UPGRADE_INHERITED_FROM_MANIFEST="true"
            fi
            if [[ "$APPLE_PLATFORMS_EXPLICIT" != "true" && -n "$m_appleplatforms" ]]; then
                APPLE_PLATFORMS_INPUT="$m_appleplatforms"
                # shellcheck disable=SC2034
                UPGRADE_INHERITED_FROM_MANIFEST="true"
            fi
            if [[ "$ANDROID_PLATFORMS_EXPLICIT" != "true" && -n "$m_androidplatforms" ]]; then
                ANDROID_PLATFORMS_INPUT="$m_androidplatforms"
                # shellcheck disable=SC2034
                UPGRADE_INHERITED_FROM_MANIFEST="true"
            fi
        fi
    fi
fi

# Platform autodetect + the autodetect block itself live in lib/detect_platform.sh.
# shellcheck source=lib/detect_platform.sh
source "$SCRIPT_DIR/lib/detect_platform.sh"


# --- Feature categories -------------------------------------------------------

ALL_CATEGORIES="core concurrency ui testing docs error-handling packaging logging localization linting compliance memory-storage performance github persistence ai migration shrinking spatial deployment architecture intents security library"
RECOMMENDED_CATEGORIES="core concurrency ui testing docs error-handling packaging logging localization linting compliance memory-storage performance github"

# --- recommend: analyze a directory and print the suggested command ----------
# Self-contained, read-only. Lives here (after the category constants) so the
# analyzer knows the recommended vs. opt-in split without re-deriving it. Does
# its own platform/state/framework detection in lib/recommend.py; exits when done.
if [[ "$ACTION" == "recommend" ]]; then
    recommend_args=(--target "$TARGET"
                    --recommended "$RECOMMENDED_CATEGORIES"
                    --all "$ALL_CATEGORIES"
                    --self "$SCRIPT_DIR/install.sh")
    [[ "$JSON_OUTPUT" == "true" ]] && recommend_args+=(--json)
    python3 "$SCRIPT_DIR/lib/recommend.py" "${recommend_args[@]}"
    exit $?
fi

# Best-effort: capture the AppBootstrapAI git HEAD. Falls back to "unknown" if
# the bundle was extracted from a tarball or git isn't on PATH. Purely informational —
# the upgrade flow uses content hashes, not commit SHAs.
# Defined here so both install AND upgrade flows can stamp it into the manifest.
# A packaged copy (the npm MCP server ships one) carries .bundle-commit instead.
if command -v git >/dev/null 2>&1; then
    # shellcheck disable=SC2034   # read by lib/install_mode.sh (write_manifest) and lib/upgrade_mode.sh
    BUNDLE_COMMIT="$(git -C "$SCRIPT_DIR" rev-parse HEAD 2>/dev/null || echo "unknown")"
else
    # shellcheck disable=SC2034
    BUNDLE_COMMIT="unknown"
fi
if [[ "$BUNDLE_COMMIT" == "unknown" && -f "$SCRIPT_DIR/.bundle-commit" ]]; then
    BUNDLE_COMMIT="$(tr -d '[:space:]' < "$SCRIPT_DIR/.bundle-commit")"
fi

# --- audit: read-only health check against the bundle -------------------------
# Install freshness + rule-violation hotspots, each mapped to the rule and the
# skill for a deep review. Built on recommend.py's detection; exits when done.
if [[ "$ACTION" == "audit" ]]; then
    audit_args=(--target "$TARGET"
                --bundle "$SCRIPT_DIR"
                --bundle-commit "$BUNDLE_COMMIT"
                --recommended "$RECOMMENDED_CATEGORIES"
                --all "$ALL_CATEGORIES")
    [[ "$JSON_OUTPUT" == "true" ]] && audit_args+=(--json)
    [[ -n "$FAIL_ON" ]] && audit_args+=(--fail-on "$FAIL_ON")
    [[ -n "$BASELINE_PATH" ]] && audit_args+=(--baseline "$BASELINE_PATH")
    [[ "$NO_BASELINE" == "true" ]] && audit_args+=(--no-baseline)
    [[ "$NO_INSTALL_CHECK" == "true" ]] && audit_args+=(--no-install-check)
    [[ "$STEERING_ONLY" == "true" ]] && audit_args+=(--steering-only)
    [[ -n "$AUDIT_TOPIC" ]] && audit_args+=(--topic "$AUDIT_TOPIC")
    [[ "$WRITE_BASELINE" == "true" ]] && audit_args+=(--write-baseline --baseline-reason "$BASELINE_REASON")
    python3 "$SCRIPT_DIR/lib/audit.py" "${audit_args[@]}"
    exit $?
fi

# Resolve --features input into a space-separated list of category names.
# Supports composition: each comma-separated token expands independently, so
# --features recommended,ai,persistence works (recommended subset + two extras),
# and --features all is the union of every category. Tokens are de-duplicated.
resolve_features() {
    local input="$1"
    local out=""
    local token expanded c
    # Tokenize on commas via tr; the loop relies on default whitespace word-splitting.
    # Don't touch IFS — that would affect the inner loop too.
    for token in $(echo "$input" | tr ',' ' '); do
        case "$token" in
            all)         expanded="$ALL_CATEGORIES" ;;
            recommended) expanded="$RECOMMENDED_CATEGORIES" ;;
            *)           expanded="$token" ;;
        esac
        for c in $expanded; do
            # De-dupe — skip if already present.
            case " $out " in
                *" $c "*) ;;
                *) out="$out $c" ;;
            esac
        done
    done
    # Strip leading space.
    echo "${out# }"
}

SELECTED_FEATURES="$(resolve_features "$FEATURES_INPUT")"

# Validate every selected category is known.
for f in $SELECTED_FEATURES; do
    found=0
    for valid in $ALL_CATEGORIES; do
        if [[ "$f" == "$valid" ]]; then found=1; break; fi
    done
    if [[ "$found" != "1" ]]; then
        echo "error: unknown feature category: $f" >&2
        echo "       valid categories: $ALL_CATEGORIES" >&2
        echo "       presets: all, recommended" >&2
        exit 1
    fi
done

# --- --apple-platforms resolution + spatial sync ------------------------------
#
# Apple sub-platforms you target. The selector is kept consistent with the
# `spatial` feature category: targeting `visionos` pulls in the visionOS rule;
# the default (everything except visionOS) keeps it out — the lean default for
# typical iOS/macOS apps. `macos` gates the touch-on-Mac rule (apple-mac-touch.md).
# Other tokens (ios/tvos/watchos) are recorded for future platform-specific rules.
ALL_APPLE_PLATFORMS="ios macos tvos watchos visionos"
# The lean default: every Apple platform EXCEPT visionOS (opt in by naming it).
DEFAULT_APPLE_PLATFORMS="ios macos tvos watchos"

resolve_apple_platforms() {
    local input="$1" out="" token expanded p
    for token in $(echo "$input" | tr ',' ' '); do
        case "$token" in
            all) expanded="$ALL_APPLE_PLATFORMS" ;;
            *)   expanded="$token" ;;
        esac
        for p in $expanded; do
            case " $out " in *" $p "*) ;; *) out="$out $p" ;; esac
        done
    done
    echo "${out# }"
}

if [[ -n "$APPLE_PLATFORMS_INPUT" ]]; then
    SELECTED_APPLE_PLATFORMS="$(resolve_apple_platforms "$APPLE_PLATFORMS_INPUT")"
else
    SELECTED_APPLE_PLATFORMS="$DEFAULT_APPLE_PLATFORMS"
fi

# Validate tokens.
for p in $SELECTED_APPLE_PLATFORMS; do
    valid=0
    for known in $ALL_APPLE_PLATFORMS; do
        if [[ "$p" == "$known" ]]; then valid=1; break; fi
    done
    if [[ "$valid" != "1" ]]; then
        echo "error: unknown apple platform: $p" >&2
        echo "       valid: $ALL_APPLE_PLATFORMS" >&2
        echo "       preset: all" >&2
        exit 1
    fi
done

# Keep `visionos` (platform) and `spatial` (feature) in sync — they name the same
# visionOS rule. Only when Apple is in scope (no-op for android-only installs).
_set_has() { case " $1 " in *" $2 "*) return 0 ;; *) return 1 ;; esac; }
if [[ "$PLATFORM" != "android" ]]; then
    if _set_has "$SELECTED_APPLE_PLATFORMS" "visionos" && ! _set_has "$SELECTED_FEATURES" "spatial"; then
        SELECTED_FEATURES="$SELECTED_FEATURES spatial"
    fi
    if _set_has "$SELECTED_FEATURES" "spatial" && ! _set_has "$SELECTED_APPLE_PLATFORMS" "visionos"; then
        SELECTED_APPLE_PLATFORMS="$SELECTED_APPLE_PLATFORMS visionos"
    fi
fi

# Canonicalize the input string for the manifest record + upgrade-inherit (so an
# unset flag still round-trips as the explicit default).
if [[ -z "$APPLE_PLATFORMS_INPUT" ]]; then
    APPLE_PLATFORMS_INPUT="$(echo "$DEFAULT_APPLE_PLATFORMS" | tr ' ' ',')"
fi

# --- --android-platforms resolution -------------------------------------------
#
# The Android form factors you target. NO Android rule is form-factor-specific
# today, so — unlike --apple-platforms (which gates the visionOS rule via the
# `spatial` category) — this changes nothing about what installs. It's recorded
# in the manifest and is a forward-looking framework: when a form-factor rule
# (Wear OS, Android TV, Auto) is added, it will gate by these tokens.
ALL_ANDROID_PLATFORMS="phone tablet wear tv auto"
DEFAULT_ANDROID_PLATFORMS="phone tablet"

resolve_android_platforms() {
    local input="$1" out="" token expanded p
    for token in $(echo "$input" | tr ',' ' '); do
        case "$token" in
            all) expanded="$ALL_ANDROID_PLATFORMS" ;;
            *)   expanded="$token" ;;
        esac
        for p in $expanded; do
            case " $out " in *" $p "*) ;; *) out="$out $p" ;; esac
        done
    done
    echo "${out# }"
}

if [[ -n "$ANDROID_PLATFORMS_INPUT" ]]; then
    SELECTED_ANDROID_PLATFORMS="$(resolve_android_platforms "$ANDROID_PLATFORMS_INPUT")"
else
    SELECTED_ANDROID_PLATFORMS="$DEFAULT_ANDROID_PLATFORMS"
fi

for p in $SELECTED_ANDROID_PLATFORMS; do
    valid=0
    for known in $ALL_ANDROID_PLATFORMS; do
        if [[ "$p" == "$known" ]]; then valid=1; break; fi
    done
    if [[ "$valid" != "1" ]]; then
        echo "error: unknown android platform: $p" >&2
        echo "       valid: $ALL_ANDROID_PLATFORMS" >&2
        echo "       preset: all" >&2
        exit 1
    fi
done

# Canonicalize for the manifest record + upgrade-inherit.
if [[ -z "$ANDROID_PLATFORMS_INPUT" ]]; then
    ANDROID_PLATFORMS_INPUT="$(echo "$DEFAULT_ANDROID_PLATFORMS" | tr ' ' ',')"
fi

# --- --agents resolution ------------------------------------------------------
#
# AGENTS_INPUT is CSV of: claude (default), copilot, cursor, gemini, codex, kiro,
# android-studio, all.
# Resolve into SELECTED_AGENTS as a space-separated set, validate, de-dupe.
# (Function defined earlier near arg-parse so upgrade-inherit can call it.)

SELECTED_AGENTS="$(resolve_agents "$AGENTS_INPUT")"
for a in $SELECTED_AGENTS; do
    valid=0
    for known in $ALL_AGENTS; do
        if [[ "$a" == "$known" ]]; then valid=1; break; fi
    done
    if [[ "$valid" != "1" ]]; then
        echo "error: unknown agent: $a" >&2
        echo "       valid agents: $ALL_AGENTS" >&2
        echo "       presets: all" >&2
        exit 1
    fi
done

# Convenience helper used throughout the install + upgrade paths.
agents_has() {
    case " $SELECTED_AGENTS " in
        *" $1 "*) return 0 ;;
        *) return 1 ;;
    esac
}

# Validate --with-mcps recipe names early (before any writes). Each name must
# match an mcp-recipes/<name>.json file. Empty input is fine (no MCPs requested).
SELECTED_MCPS=""
if [[ -n "$WITH_MCPS" ]]; then
    if ! command -v python3 >/dev/null 2>&1; then
        echo "error: --with-mcps requires python3 on PATH (JSON merge is done in Python)." >&2
        exit 1
    fi
    SELECTED_MCPS="$(echo "$WITH_MCPS" | tr ',' ' ')"
    for mcp_name in $SELECTED_MCPS; do
        if [[ ! -f "$MCP_RECIPES_DIR/$mcp_name.json" ]]; then
            echo "error: unknown MCP recipe: $mcp_name" >&2
            echo "       run --list-mcps to see available recipes" >&2
            exit 1
        fi
    done
fi

# Inclusion predicates + helpers live in lib/predicates.sh — sourced here
# so the rest of this script (and the mode files) can call them.
# shellcheck source=lib/predicates.sh
source "$SCRIPT_DIR/lib/predicates.sh"


# --- Mutation wrapper for --dry-run support -----------------------------------

# Run a command, or print what would have run under --dry-run.
# Usage: act "human-readable description" <command> <args...>
act() {
    local desc="$1"; shift
    if [[ "$DRY_RUN" == "true" ]]; then
        echo "[dry-run] $desc"
    else
        "$@"
    fi
}


# Detect the bundle's GitHub remote (owner/repo) so the upgrade plan can print
# a compare URL like https://github.com/owner/repo/compare/<old>...<new>.
# Empty string if SCRIPT_DIR isn't a git checkout, has no `origin` remote, or
# the remote isn't on github.com.
# shellcheck disable=SC2034   # read by lib/upgrade_mode.sh
BUNDLE_GH_REMOTE=""
if command -v git >/dev/null 2>&1; then
    _remote_url="$(git -C "$SCRIPT_DIR" remote get-url origin 2>/dev/null || echo "")"
    if [[ -n "$_remote_url" ]]; then
        # Match SSH (git@github.com:owner/repo[.git]) and HTTPS forms.
        if [[ "$_remote_url" =~ github\.com[:/]([^/]+)/([^/]+)$ ]]; then
            _owner="${BASH_REMATCH[1]}"
            _repo="${BASH_REMATCH[2]%.git}"
            # shellcheck disable=SC2034
            BUNDLE_GH_REMOTE="$_owner/$_repo"
        fi
    fi
fi

# Where the bundle can be cloned from, recorded in the manifest so agents can
# find or re-clone it later. Credentials in the remote URL are stripped; a
# checkout with no usable remote falls back to the canonical repo.
# shellcheck disable=SC2034   # read by lib/install_mode.sh and lib/upgrade_mode.sh
BUNDLE_REPO_URL="https://github.com/kelvinkosbab/AppBootstrapAI"
if [[ -n "${_remote_url:-}" && "$_remote_url" =~ ^(https://|git@) ]]; then
    # shellcheck disable=SC2034
    BUNDLE_REPO_URL="$(printf '%s' "$_remote_url" | sed -E 's#^https://[^/@]+@#https://#')"
fi

# --list-mcps and --list handlers — both exit 0 after printing.
# shellcheck source=lib/list_modes.sh
source "$SCRIPT_DIR/lib/list_modes.sh"

# --upgrade dispatch — assembles inputs for lib/upgrade.py, exits after.
# shellcheck source=lib/upgrade_mode.sh
source "$SCRIPT_DIR/lib/upgrade_mode.sh"

# --- --uninstall mode ---------------------------------------------------------
#
# Walks the manifest, classifies each tracked file (safe-delete / user-edited /
# user-protected), removes the safe ones, strips the .gitignore block, removes
# the manifest itself. MCP entries get the same 3-way safety: removed if
# unchanged since install, skipped otherwise unless --force.

if [[ "$ACTION" == "uninstall" ]]; then
    if [[ ! -d "$TARGET" ]]; then
        echo "error: target directory does not exist: $TARGET" >&2
        exit 1
    fi
    TARGET="$(cd "$TARGET" && pwd)"
    manifest_path="$TARGET/.claude/.appbootstrap-manifest.json"

    if [[ ! -f "$manifest_path" ]]; then
        echo "error: no manifest at $manifest_path" >&2
        echo "       This target does not appear to be an AppBootstrapAI install." >&2
        echo "       Nothing to uninstall." >&2
        exit 1
    fi

    echo "==> Uninstalling AppBootstrapAI from $TARGET"
    if [[ "$DRY_RUN" == "true" ]]; then
        echo "    [DRY RUN] No files will be deleted. Re-run without --dry-run to apply."
    fi

    settings_local_path="$TARGET/.claude/settings.local.json"

    # All uninstall logic — file classification, deletion, MCP cleanup,
    # gitignore strip, manifest removal. See lib/uninstall.py.
    python3 "$SCRIPT_DIR/lib/uninstall.py" \
        "$manifest_path" "$TARGET" "$settings_local_path" \
        "$FORCE_CONFLICTS" "$PURGE" "$KEEP_MCPS" "$DRY_RUN"

    exit 0
fi

# Install mode — the default path. Skills + rules + agents + manifest setup.
# shellcheck source=lib/install_mode.sh
source "$SCRIPT_DIR/lib/install_mode.sh"


# --with-mcps merge — calls lib/mcp_merge.py, parses output, prints setup notes.
# shellcheck source=lib/install_mcps.sh
source "$SCRIPT_DIR/lib/install_mcps.sh"

# --- Token-saving tips (only fires when there's actually room to optimize) ---
#
# AI agents pay for every token of installed context. Suggest narrower flags
# when the chosen ones bring in rules the project probably doesn't need.
TOKEN_TIPS=()
if [[ "$PLATFORM" == "both" ]]; then
    TOKEN_TIPS+=("Targeting only one platform? Re-run with --platform apple (or android) to skip the other side's rules entirely. Example: an iOS-only app doesn't need Android rules — even though they wouldn't fire on .swift files, omitting them keeps the installed catalog leaner.")
fi
if [[ "$FEATURES_INPUT" == "all" ]]; then
    TOKEN_TIPS+=("--features all installs every category, including specialized opt-ins (persistence/Core Data, ai/Foundation Models, migration/XML→Compose, shrinking/R8, spatial/visionOS, deployment/TestFlight+Play) you may not use. --features recommended (default) is leaner; opt into specifics explicitly: --features recommended,ai.")
fi
if [[ "$APPLE_LANG" == "both" ]] && [[ "$PLATFORM" != "android" ]]; then
    TOKEN_TIPS+=("Pure-Swift project? --apple-language swift (default) skips the two apple-objc-* rules. Only use 'both' if you actually have .h/.m/.mm sources.")
fi

if [[ "${#TOKEN_TIPS[@]}" -gt 0 ]]; then
    echo ""
    echo "Token-saving tips (you're paying for AI context — narrow scope = leaner bill):"
    for tip in "${TOKEN_TIPS[@]}"; do
        echo "  - $tip"
    done
    echo "  See the README 'Saving AI tokens' section for prompt-discipline tips."
fi
