#!/usr/bin/env bash
# Every test of the project, one after the other, on synthetic media only; it does not stop at the first failure.
#
# Usage: scripts/test-all.sh [--skip-docker] [--with-ollama] [--only STEP[,STEP...]]
#   --skip-docker  leave out scripts/test-docker.sh (images, compose files, full cycle), the longest part
#   --with-ollama  add the tests with the real vision model (pytest -m ollama): starts Ollama, downloads the model if
#                  it is not in the volume (about 3.3 GB) and stops Ollama afterwards unless it was already running
#   --only STEP    run just these steps (the CI runs one per job, in parallel); it replaces the two options above.
#                  Steps: pytest, interface (tsc and unit tests), browser (Playwright), ollama, docker
#
# Order: pytest, interface, browser, ollama, docker (scripts/test-docker.sh).
# The browser tests and test-docker.sh both publish 127.0.0.1:8080, so nothing else may hold that port.
set -uo pipefail

cd "$(dirname "$0")/.." || exit 2

SKIP_DOCKER=
WITH_OLLAMA=
ONLY=
while (($#)); do
    case $1 in
        --skip-docker) SKIP_DOCKER=1 ;;
        --with-ollama) WITH_OLLAMA=1 ;;
        --only)
            [[ -n ${2:-} ]] || { echo "--only needs a step" >&2; exit 2; }
            ONLY="$ONLY ${2//,/ }"
            shift ;;
        -h | --help) sed -n '2,/^set /p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
        *) echo "unknown argument: $1" >&2; exit 2 ;;
    esac
    shift
done
for name in $ONLY; do
    case $name in
        pytest | interface | browser | ollama | docker) ;;
        *) echo "unknown step: $name" >&2; exit 2 ;;
    esac
done
if [[ -z $ONLY ]]; then
    ONLY="pytest interface browser"
    [[ -z $WITH_OLLAMA ]] || ONLY="$ONLY ollama"
    [[ -n $SKIP_DOCKER ]] || ONLY="$ONLY docker"
fi
wants() { [[ " $ONLY " == *" $1 "* ]]; }

busy=$(docker ps --filter publish=8080 --format '{{.Names}}')
if [[ -n $busy ]]; then
    echo "port 8080 is held by: $busy" >&2
    echo "stop it first (the browser tests and test-docker.sh need the port)" >&2
    exit 2
fi

results=()
failures=0

step() { # name command...
    local name=$1 started=$SECONDS status=0
    shift
    printf '\n=== %s ===\n' "$name"
    "$@" || status=$?
    if ((status == 0)); then
        results+=("ok    $name ($((SECONDS - started)) s)")
    else
        results+=("FAIL  $name ($((SECONDS - started)) s)")
        failures=$((failures + 1))
    fi
}

browser_tests() {
    local status=0
    docker compose run --rm -T dev python frontend/e2e/make_media.py || return 1
    docker compose run --rm -T e2e npm run check || status=1
    MUSIC_DIR=./dev-media/e2e-music docker compose run --rm -T e2e npm test || status=1
    docker compose stop editor nginx
    return $status
}

# The tests with the real model skip themselves when Ollama or the model is missing, which would pass without
# testing anything: here a skip is a failure.
ollama_tests() {
    local status=0 output was_running
    was_running=$(docker compose ps -q --status running ollama)
    docker compose up -d --wait ollama || return 1
    docker compose run --rm -T ollama-pull || status=1
    if ((status == 0)); then
        output=$(docker compose run --rm -T dev pytest -m ollama -q -rs 2>&1) || status=1
        printf '%s\n' "$output"
        if grep -q skipped <<<"$output"; then echo "the Ollama tests were skipped" >&2; status=1; fi
    fi
    [[ -n $was_running ]] || docker compose stop ollama
    return $status
}

if wants pytest; then step "pytest" docker compose run --rm -T dev pytest -q; fi
if wants interface; then
    step "interface: tsc" docker compose run --rm -T ui-dev npm run check
    step "interface: unit tests" docker compose run --rm -T ui-dev npm test
fi
if wants browser; then step "browser tests" browser_tests; fi
if wants ollama; then step "ollama tests" ollama_tests; fi
if wants docker; then step "test-docker.sh" scripts/test-docker.sh; fi

printf '\n'
printf '%s\n' "${results[@]}"
if ((failures)); then
    echo "$failures of ${#results[@]} steps failed"
    exit 1
fi
echo "all ${#results[@]} steps passed"
