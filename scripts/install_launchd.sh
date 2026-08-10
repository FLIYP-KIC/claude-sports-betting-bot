#!/usr/bin/env bash
#
# install_launchd.sh — install/reload the Amilli sports-betting-bot launchd
# agents (T3.1). Idempotent: safe to re-run any time (after editing a
# plist, adding a new one under scripts/launchd/, or just to check status).
#
# Usage:
#   scripts/install_launchd.sh              install/reload all agents, print status
#   scripts/install_launchd.sh --uninstall   bootout + remove all agents, print status
#
# ── ET-vs-local time caveat ────────────────────────────────────────────────
# Every plist's StartCalendarInterval fires by THIS MAC'S LOCAL SYSTEM
# CLOCK — launchd has no timezone field. The target schedule (status.md §7)
# is expressed in US Eastern Time. Each .plist under scripts/launchd/
# documents, in its own comment header, the exact ET -> local Hour/Minute
# mapping chosen assuming this Mac runs a FIXED MST clock (UTC-7, no DST) —
# see com.amilli.picks-morning.plist for the full derivation and the
# November DST-boundary fallback values. If that assumption is wrong for
# this machine, edit the Hour values in scripts/launchd/*.plist and re-run
# this installer to reload them.
set -euo pipefail

PROJECT_ROOT="/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot"
# Logs deliberately live OUTSIDE the project tree. ~/Documents is TCC-protected;
# launchd's xpcproxy opens StandardOutPath before exec, and a stale
# com.apple.macl grant on a log file there makes posix_spawn fail with EPERM,
# killing the job in ~20ms with no output. See any scripts/launchd/*.plist header.
LOG_DIR="$HOME/Library/Logs/amilli"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLIST_SRC_DIR="$SCRIPT_DIR/launchd"
PLIST_DEST_DIR="$HOME/Library/LaunchAgents"
UID_DOMAIN="gui/$(id -u)"

# Keep in sync with scripts/launchd/*.plist. Used by --uninstall and status;
# a label missing here is silently orphaned on uninstall (that is exactly what
# happened to close-capture before 2026-07-17).
LABELS=(
    com.amilli.picks-morning
    com.amilli.digest-noon
    com.amilli.autograde-nightly
    com.amilli.close-capture
    com.amilli.weekly-summary
)

log() { printf '%s\n' "$*"; }

print_status() {
    log ""
    log "── launchd agent status (${UID_DOMAIN}) ──────────────────────────"
    for label in "${LABELS[@]}"; do
        if launchctl print "$UID_DOMAIN/$label" >/dev/null 2>&1; then
            state="$(launchctl print "$UID_DOMAIN/$label" 2>/dev/null \
                | awk -F '= ' '/state = /{print $2; exit}')"
            log "  [loaded]  $label  (state: ${state:-unknown})"
        else
            log "  [ABSENT]  $label"
        fi
    done
    log "────────────────────────────────────────────────────────────────"
}

uninstall_all() {
    log "Uninstalling Amilli launchd agents..."
    for label in "${LABELS[@]}"; do
        if launchctl print "$UID_DOMAIN/$label" >/dev/null 2>&1; then
            if launchctl bootout "$UID_DOMAIN/$label" 2>/dev/null; then
                log "  removed: $label"
            else
                log "  [WARN] bootout failed for $label (may already be gone)"
            fi
        else
            log "  already absent: $label"
        fi
        rm -f "$PLIST_DEST_DIR/$label.plist"
    done
    print_status
}

install_all() {
    if [ ! -d "$PLIST_SRC_DIR" ]; then
        log "[ERROR] plist source dir not found: $PLIST_SRC_DIR"
        exit 1
    fi
    if [ ! -x "$PROJECT_ROOT/.venv/bin/python" ]; then
        log "[WARN] $PROJECT_ROOT/.venv/bin/python not found."
        log "       Agents will fail until the venv exists there — see CLAUDE.md setup:"
        log "       cd \"$PROJECT_ROOT\" && python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt"
    fi

    mkdir -p "$PLIST_DEST_DIR"
    mkdir -p "$LOG_DIR"
    log "Log directory ready: $LOG_DIR"

    shopt -s nullglob
    plists=("$PLIST_SRC_DIR"/*.plist)
    shopt -u nullglob
    if [ ${#plists[@]} -eq 0 ]; then
        log "[ERROR] no .plist files found in $PLIST_SRC_DIR"
        exit 1
    fi

    for src in "${plists[@]}"; do
        label="$(basename "$src" .plist)"
        dest="$PLIST_DEST_DIR/$label.plist"

        cp "$src" "$dest"
        log "Copied $label.plist -> $dest"

        # Idempotent reload: bootout first if already loaded, then
        # bootstrap fresh so edited Hour/Minute values actually take.
        if launchctl print "$UID_DOMAIN/$label" >/dev/null 2>&1; then
            launchctl bootout "$UID_DOMAIN/$label" 2>/dev/null || true
        fi
        launchctl bootstrap "$UID_DOMAIN" "$dest"
        launchctl enable "$UID_DOMAIN/$label"
        log "  bootstrapped: $label"
    done

    print_status
    log ""
    log "NOTE: schedules assume this Mac's clock is fixed MST (UTC-7, no DST)."
    log "See the comment header in each scripts/launchd/*.plist for the ET-vs-local"
    log "mapping and the EST-period (Nov-Mar) fallback Hour values."
}

main() {
    if [ "${1:-}" = "--uninstall" ]; then
        uninstall_all
        exit 0
    fi
    install_all
}

main "$@"
