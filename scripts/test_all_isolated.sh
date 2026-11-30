#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python_cmd=$1
workers=$2
shift 2
if ! "$python_cmd" -c 'import django, psycopg, sentry_sdk, tblib'; then
    printf 'Install the full test dependencies from requirements-test.txt.\n' >&2
    exit 1
fi
mkdir -p .tmp
profile_root=$(mktemp -d /tmp/kidsmap-task33-qa04-dev-XXXXXX)
socket_root="/var/tmp/kidsmap-task33-qa04-socket-${profile_root##*/}"
socket_dir="$socket_root/socket"
container_id=''
cleanup() {
    if [[ -n "$container_id" ]]; then
        docker rm --force --volumes "$container_id" >/dev/null
    fi
    rmdir "$socket_dir" "$socket_root" 2>/dev/null || true
    printf 'Quality evidence: %s\n' "$profile_root"
}
trap cleanup EXIT
mkdir -m 0700 "$socket_root"
mkdir -m 0777 "$socket_dir"
container_id=$(docker run -d --network none \
    --mount "type=bind,source=$socket_dir,target=/qa-socket" \
    -e POSTGRES_USER=qa_stage04 -e POSTGRES_DB=qa_stage04 -e PGHOST=/qa-socket \
    -e POSTGRES_HOST_AUTH_METHOD=trust postgres:17-alpine \
    postgres -c listen_addresses= -c unix_socket_directories=/var/run/postgresql,/qa-socket)
ready() {
    docker exec "$container_id" sh -c 'test "$(cat /proc/1/comm)" = postgres && pg_isready -h /qa-socket -U qa_stage04 -d qa_stage04'
}
for attempt in $(seq 60); do
    if ready; then break; fi
    sleep 1
done
ready
"$python_cmd" scripts/run_isolated_quality.py --profile-root "$profile_root" \
    --socket-dir "$socket_dir" --execution split --workers "$workers" "$@"
