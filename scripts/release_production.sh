#!/usr/bin/env bash
set -Eeuo pipefail

# Единственный production release path. Скрипт предполагает, что checkout уже
# проверен и находится на согласованном commit; он не изменяет БД и не удаляет
# рабочие каталоги.
APP_DIR="${ISLAND_PROD_CHECKOUT:-/home/makc/Apps/island}"
LOG_FILE="${ISLAND_RELEASE_DISK_LOG:-/home/makc/Apps/island/logs/release_disk_usage.log}"
COMPOSE=(docker compose -p island -f docker-compose.yml -f docker-compose.production-storage.yml)
BUILD_COMPOSE=(docker compose -p island-reactions-release -f docker-compose.yml -f docker-compose.production-storage.yml)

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
exec 3> >(tee -a "$LOG_FILE" >&2)

record_disk() {
    local label="$1"
    {
        printf '\n[%s] %s\n' "$(date -Is)" "$label"
        df -PB1 /
        docker system df || true
    } >&3
}

fail() {
    printf '[%s] FAILED: %s\n' "$(date -Is)" "$*" >&3
    exit 1
}

cd "$APP_DIR"
[[ -z "$(git status --porcelain)" ]] || fail "production checkout is dirty"
record_disk before_release
./scripts/release_disk_guard.sh preflight
record_disk after_preflight

"${BUILD_COMPOSE[@]}" build app
record_disk after_build

docker tag island-reactions-release-app:latest island-app:release-$(git rev-parse --short HEAD)
docker tag island-reactions-release-app:latest island-app:latest
"${COMPOSE[@]}" up -d --no-build app
record_disk after_deploy

ready=0
for _ in $(seq 1 30); do
    if curl -fsS https://www.islanddream.ru/ >/dev/null \
        && curl -fsS https://www.islanddream.ru/sw.js | grep -q 'island-pwa-v'; then
        ready=1
        break
    fi
    sleep 2
done
(( ready == 1 )) || fail "production smoke did not become ready"
record_disk after_smoke

./scripts/release_disk_guard.sh cleanup --smoke-ok
record_disk after_cleanup
printf '[%s] release_ok commit=%s\n' "$(date -Is)" "$(git rev-parse HEAD)" >&3
