#!/usr/bin/env bash
set -euo pipefail

# Restore verification with no Docker volume. The database lives in tmpfs and
# the container is always removed by the trap, including failed restores.

DUMP_PATH="${1:-}"
PG_IMAGE="${PG_IMAGE:-postgres:17.12}"
TMPFS_SIZE="${RESTORE_TMPFS_SIZE:-512m}"
if [[ -z "$DUMP_PATH" || ! -f "$DUMP_PATH" ]]; then
    echo "usage: $0 /path/to/backup.dump" >&2
    exit 2
fi

name="island-restore-check-$$"
db="restore_check"
before_volumes="$(docker volume ls -q | sort)"
cleanup() {
    docker rm -f "$name" >/dev/null 2>&1 || true
    after_volumes="$(docker volume ls -q | sort)"
    if [[ "$before_volumes" != "$after_volumes" ]]; then
        echo "ERROR: restore check changed Docker volume inventory" >&2
        diff -u <(printf '%s\n' "$before_volumes") <(printf '%s\n' "$after_volumes") || true
        exit 1
    fi
}
trap cleanup EXIT

docker run -d --name "$name" \
    --tmpfs "/var/lib/postgresql/data:rw,size=$TMPFS_SIZE" \
    -e POSTGRES_PASSWORD=restore-only \
    "$PG_IMAGE" >/dev/null

for _ in $(seq 1 40); do
    docker exec "$name" pg_isready -U postgres >/dev/null 2>&1 && break
    sleep 1
done

mounts="$(docker inspect "$name" --format '{{range .Mounts}}{{.Type}}:{{.Destination}} {{end}}')"
tmpfs="$(docker inspect "$name" --format '{{json .HostConfig.Tmpfs}}')"
[[ "$tmpfs" == *"/var/lib/postgresql/data"* ]] || {
    echo "ERROR: restore data mount is not tmpfs: mounts=$mounts tmpfs=$tmpfs" >&2
    exit 1
}
[[ "$mounts" != *"volume:"* ]] || {
    echo "ERROR: restore check unexpectedly attached a Docker volume: $mounts" >&2
    exit 1
}

docker exec "$name" createdb -U postgres "$db"
docker exec -i "$name" pg_restore -U postgres -d "$db" --no-owner --no-acl --exit-on-error < "$DUMP_PATH"
docker exec "$name" psql -U postgres -d "$db" -Atc \
    "SELECT (SELECT count(*) FROM users),(SELECT count(*) FROM dreams),(SELECT count(*) FROM feed_posts);"
echo "restore_verified_tmpfs image=$PG_IMAGE"
