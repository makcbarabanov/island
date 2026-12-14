#!/usr/bin/env bash
set -euo pipefail

# Guard for the Island production release path.
# It never touches volumes, containers, PostgreSQL, media or other repositories.
# BuildKit cache is changed only by the explicit post-smoke cleanup path below.

APP_IMAGE="${ISLAND_APP_IMAGE:-island-app}"
APP_CONTAINER="${ISLAND_APP_CONTAINER:-island-app-1}"
WARN_GIB="${ISLAND_DISK_WARN_GIB:-4}"
BLOCK_GIB="${ISLAND_DISK_BLOCK_GIB:-2}"
TMP_ROOT="${ISLAND_RELEASE_TMP_ROOT:-/tmp}"
BUILD_CACHE_KEEP_BYTES="${ISLAND_BUILD_CACHE_KEEP_BYTES:-536870912}"

gib_bytes() {
    echo $(( "$1" * 1024 * 1024 * 1024 ))
}

free_bytes() {
    df -PB1 / | awk 'NR == 2 { print $4 }'
}

image_id() {
    docker image inspect "$1" --format '{{.Id}}' 2>/dev/null || true
}

disk_gate() {
    local free warn block
    free="$(free_bytes)"
    warn="$(gib_bytes "$WARN_GIB")"
    block="$(gib_bytes "$BLOCK_GIB")"
    echo "disk_free_bytes=$free disk_warn_bytes=$warn disk_block_bytes=$block"
    if (( free < block )); then
        echo "BLOCKED: свободное место ниже ${BLOCK_GIB} GiB; релиз остановлен." >&2
        return 2
    fi
    if (( free < warn )); then
        echo "WARNING: свободное место ниже ${WARN_GIB} GiB; продолжайте только после проверки размера сборки." >&2
    fi
}

rotate_rollback_tags() {
    local current prior_one
    current="$(docker inspect "$APP_CONTAINER" --format '{{.Image}}' 2>/dev/null || true)"
    if [[ -z "$current" ]]; then
        echo "BLOCKED: контейнер $APP_CONTAINER не найден; нельзя определить рабочий образ." >&2
        return 2
    fi
    prior_one="$(image_id "$APP_IMAGE:rollback-1")"
    [[ -n "$prior_one" ]] || prior_one="$(image_id "$APP_IMAGE:rollback")"

    # Before a build: current becomes rollback-1, the previous checked image becomes rollback-2.
    docker tag "$current" "$APP_IMAGE:rollback-1"
    if [[ -n "$prior_one" && "$prior_one" != "$current" ]]; then
        docker tag "$prior_one" "$APP_IMAGE:rollback-2"
    fi
    docker tag "$current" "$APP_IMAGE:rollback"
    echo "rollback_current=$current"
    echo "rollback_previous=${prior_one:-none}"
}

protected_ids() {
    local current one two
    current="$(docker inspect "$APP_CONTAINER" --format '{{.Image}}')"
    one="$(image_id "$APP_IMAGE:rollback-1")"
    two="$(image_id "$APP_IMAGE:rollback-2")"
    printf '%s\n' "$current" "$one" "$two" | sed '/^$/d' | sort -u
}

cleanup_island_images() {
    local dry_run="${1:-0}" protected ref id
    mapfile -t protected < <(protected_ids)
    local -a delete_refs=()
    while read -r ref id; do
        [[ -n "$ref" && "$ref" == "$APP_IMAGE:"* ]] || continue
        if ! printf '%s\n' "${protected[@]}" | grep -Fxq "$id"; then
            delete_refs+=("$ref")
        fi
    done < <(docker image ls --no-trunc --format '{{.Repository}}:{{.Tag}} {{.ID}}')

    if ((${#delete_refs[@]} == 0)); then
        echo "island_image_cleanup=none"
        return 0
    fi
    printf 'island_image_delete=%s\n' "${delete_refs[@]}"
    if [[ "$dry_run" == "1" ]]; then
        echo "island_image_cleanup=dry-run"
    else
        docker image rm "${delete_refs[@]}"
    fi
}

ensure_no_active_builds() {
    if ps -eo args= | grep -E '[d]ocker (build|compose.*build)|[b]uildkit|[b]uildx' >/dev/null 2>&1; then
        echo "BLOCKED: обнаружена активная сборка; BuildKit cleanup отменён." >&2
        return 2
    fi
}

cleanup_build_cache() {
    local dry_run="${1:-0}"
    if [[ "$dry_run" == "1" ]]; then
        echo "build_cache_cleanup=dry-run keep_bytes=$BUILD_CACHE_KEEP_BYTES"
        docker system df
        return 0
    fi
    ensure_no_active_builds
    docker builder prune --all --force --keep-storage "$BUILD_CACHE_KEEP_BYTES"
    echo "build_cache_keep_bytes=$BUILD_CACHE_KEEP_BYTES"
}

cleanup_marked_temp_builds() {
    local dry_run="${1:-0}"
    # Only directories created by a release helper and explicitly marked complete are eligible.
    # Existing ad-hoc /tmp snapshots and engineer work copies are intentionally preserved.
    local d removed=0
    while IFS= read -r -d '' d; do
        [[ -f "$d/.island-release-complete" ]] || continue
        [[ ! -d "$d/.git" ]] || continue
        if command -v lsof >/dev/null 2>&1 && lsof +D "$d" >/dev/null 2>&1; then
            echo "temp_build_preserved_in_use=$d" >&2
            continue
        fi
        if [[ "$dry_run" == "1" ]]; then
            echo "temp_build_would_delete=$d"
        else
            rm -rf -- "$d"
            echo "temp_build_deleted=$d"
        fi
        removed=$((removed + 1))
    done < <(find "$TMP_ROOT" -mindepth 1 -maxdepth 1 -type d -name 'island-release-build-*' -user "$(id -un)" -mtime +1 -print0 2>/dev/null)
    echo "temp_build_deleted_count=$removed"
}

usage() {
    cat <<'EOF'
Usage:
  release_disk_guard.sh preflight   # disk gate + rotate rollback-1/rollback-2
  release_disk_guard.sh cleanup --smoke-ok  # post-smoke image/cache/temp cleanup
  release_disk_guard.sh cleanup --dry-run  # read-only cleanup candidate report
  release_disk_guard.sh check       # read-only disk and protected-image report
EOF
}

case "${1:-}" in
    preflight)
        disk_gate
        rotate_rollback_tags
        ;;
    cleanup)
        dry_run=0
        if [[ "${2:-}" == "--dry-run" ]]; then
            dry_run=1
        else
            [[ "${2:-}" == "--smoke-ok" ]] || { echo "cleanup requires --smoke-ok after successful production smoke" >&2; exit 2; }
        fi
        ensure_no_active_builds
        cleanup_island_images "$dry_run"
        cleanup_build_cache "$dry_run"
        cleanup_marked_temp_builds "$dry_run"
        ;;
    check)
        disk_gate
        printf 'current_image=%s\n' "$(docker inspect "$APP_CONTAINER" --format '{{.Image}}')"
        printf 'rollback_1=%s\n' "$(image_id "$APP_IMAGE:rollback-1")"
        printf 'rollback_2=%s\n' "$(image_id "$APP_IMAGE:rollback-2")"
        ;;
    *)
        usage >&2
        exit 2
        ;;
esac
