#!/usr/bin/env bash
# MapleDividends build: refresh data from SEC EDGAR, parse, generate static site into dist/
# Usage: ./build.sh            (full: fetch + parse + build)
#        SKIP_FETCH=1 ./build.sh  (rebuild site from cached data)
set -euo pipefail
# Production must never publish the committed-data preview after a failed refresh.
if [[ "${REQUIRE_FRESH_DATA:-0}" == 1 && -n "${SKIP_FETCH:-}" ]]; then
  echo "Production requires a full EDGAR refresh; SKIP_FETCH is not allowed." >&2
  exit 1
fi
cd "$(dirname "$0")"
python3 -m pip install -q -r requirements.txt 2>/dev/null || python3 -m pip install -q --break-system-packages -r requirements.txt
# Snapshot committed data for local preview recovery only.
# If a pipeline or site build step fails, clean-restore the snapshot (including
# deletion of partial/new files). Only local previews retry from committed data;
# production exits with failure so the existing Cloudflare deployment stays live.
DATA_SNAPSHOT="$(mktemp -d)"
trap 'rm -rf "$DATA_SNAPSHOT"' EXIT
cp -a data/. "$DATA_SNAPSHOT/"
restore_data() {
  echo "Restoring committed data" >&2
  rm -rf data
  mkdir data
  cp -a "$DATA_SNAPSHOT/." data/
}
run_pipeline() {
  if [ -z "${SKIP_FETCH:-}" ]; then
    if ls pipeline/issuers_*.xlsx >/dev/null 2>&1; then
      python3 pipeline/universe.py || return 1
    else
      echo "No TSX issuer list (internal file); using committed data/universe.json"
    fi
    python3 pipeline/fetch_edgar.py || return 1
    DATASET=us MAXDOCS=24 python3 pipeline/fetch_edgar.py || return 1
  fi
  python3 pipeline/parse.py || return 1
  python3 pipeline/bigpayers.py || return 1
  DATASET=us python3 pipeline/parse.py || return 1
}
if ! run_pipeline; then
  restore_data
  if [[ "${REQUIRE_FRESH_DATA:-0}" == 1 ]]; then
    echo "EDGAR refresh or parse failed; refusing production build/deploy." >&2
    exit 1
  fi
  python3 site/build.py
elif ! python3 site/build.py; then
  restore_data
  if [[ "${REQUIRE_FRESH_DATA:-0}" == 1 ]]; then
    echo "Fresh-data site build failed; refusing production deploy." >&2
    exit 1
  fi
  python3 site/build.py
fi
