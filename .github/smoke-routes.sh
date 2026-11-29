#!/usr/bin/env bash
#
# Waits until the stack behind the proxy at $1 answers every route production depends on, and fails
# after five minutes otherwise. The API needs about 35 seconds after its start.
set -euo pipefail

BASE="${1:?usage: smoke-routes.sh <base url>}"
DEADLINE=$((SECONDS + 300))

# route, then a string the body must contain
ROUTES=(
  "/api/instances/|\"instance\""
  "/|<html"
  "/god-mode/|<html"
  "/spaces/|<html"
  "/live/health|"
)

check() {
  local route="${1%%|*}" want="${1#*|}" body
  body=$(curl -fsS --max-time 10 "${BASE}${route}") || return 1
  [ -z "$want" ] || grep -qF -- "$want" <<<"$body"
}

for entry in "${ROUTES[@]}"; do
  until check "$entry"; do
    if [ "$SECONDS" -ge "$DEADLINE" ]; then
      echo "No answer from ${entry%%|*} within five minutes" >&2
      exit 1
    fi
    sleep 5
  done
  echo "ok ${entry%%|*}"
done
