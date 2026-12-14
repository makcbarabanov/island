#!/usr/bin/env bash
set -Eeuo pipefail

# Read-only monitor. Не удаляет кеш, образы, каталоги или пользовательские данные.
APP_DIR="${ISLAND_PROD_CHECKOUT:-/home/makc/Apps/island-reactions-release-21e4cad}"
LOG_FILE="${ISLAND_RELEASE_DISK_LOG:-/home/makc/Apps/island/logs/release_disk_usage.log}"
mkdir -p "$(dirname "$LOG_FILE")"

rotate_log() {
    local max_bytes=5242880
    [[ -f "$LOG_FILE" ]] || return 0
    (( $(stat -c %s "$LOG_FILE") < max_bytes )) && return 0
    mv -f -- "$LOG_FILE.2" "$LOG_FILE.3" 2>/dev/null || true
    mv -f -- "$LOG_FILE.1" "$LOG_FILE.2" 2>/dev/null || true
    mv -f -- "$LOG_FILE" "$LOG_FILE.1"
}

rotate_log
{
    printf '\n[%s] scheduled_disk_check\n' "$(date -Is)"
    df -PB1 /
    docker system df
    if [[ -x "$APP_DIR/scripts/release_disk_guard.sh" ]]; then
        "$APP_DIR/scripts/release_disk_guard.sh" check || true
    fi
} >> "$LOG_FILE"
