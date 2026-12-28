#!/usr/bin/env bash
# Local images only. No published ports, production data, Telegram sessions or env files.
set -euo pipefail
df -h . /tmp
work=$(mktemp -d -t igrushek-bench-XXXXXXXX)
suffix=${work##*-}
net=igrushek-bench-$suffix
pg=$net-postgres
app=$net-app
cleanup() {
    for name in "$app" "$pg"; do
        if [[ $(docker inspect --format '{{index .Config.Labels "bench"}}' "$name" 2>/dev/null || :) == "$suffix" ]]; then
            docker rm -fv "$name" >/dev/null || :
        fi
    done
    rmdir "$work"
}
trap cleanup EXIT
trap 'exit 1' HUP TERM INT
# Optional disjoint CPU sets for a dedicated runner. Pinning constrains
# these containers only. Other processes on this host may still contend.
pg_cpu=(--cpus=1)
app_cpu=(--cpus="${BENCH_CPUS:-1.5}")
if [[ -n ${BENCH_PG_SET:-} ]]; then pg_cpu+=(--cpuset-cpus="$BENCH_PG_SET"); fi
if [[ -n ${BENCH_APP_SET:-} ]]; then app_cpu+=(--cpuset-cpus="$BENCH_APP_SET"); fi
# Use a private loopback namespace shared only by this runner and its DB.
# No bridge, host network, Docker address pool or published port required.
docker run -d --pull=never --name "$pg" --label "bench=$suffix" --network none \
    --tmpfs /var/lib/postgresql:rw,size=256m --memory=512m "${pg_cpu[@]}" -e POSTGRES_HOST_AUTH_METHOD=trust \
    -e POSTGRES_DB=load_test "${BENCH_PG_IMAGE:-postgres:18.7-bookworm}" >/dev/null
for _ in {1..60};do
    if docker exec "$pg" pg_isready -h 127.0.0.1 -U postgres -d load_test >/dev/null; then break;fi
    sleep 1
done
if [[ $# == 0 ]]; then set -- 10/0/1 100/0/1 300/0/0 300/0/1 300/100/1;fi
docker run --pull=never --name "$app" --label "bench=$suffix" --network "container:$pg" --memory=768m "${app_cpu[@]}" \
    --pids-limit=128 --read-only --cap-drop ALL --security-opt no-new-privileges --tmpfs /tmp:size=48m \
    -e GAME_MEDIA_CPUS="${BENCH_MEDIA_SET:-}" \
    -e GAME_SPLIT_MEDIA="${GAME_SPLIT_MEDIA:-1}" -e MALLOC_ARENA_MAX=2 -e PYTHONPATH=/srv -v "$PWD/tools/load_games.py:/srv/load_games.py:ro" \
    "${BENCH_IMAGE:?set BENCH_IMAGE to local studio/igrushek image}" python -u /srv/load_games.py "$@"
