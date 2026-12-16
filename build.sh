#!/usr/bin/env bash
# MapleDividends build: refresh data from SEC EDGAR, parse, generate static site into dist/
# Usage: ./build.sh            (full: fetch + parse + build)
#        SKIP_FETCH=1 ./build.sh  (rebuild site from cached data)
set -euo pipefail
cd "$(dirname "$0")"
python3 -m pip install -q -r requirements.txt 2>/dev/null || python3 -m pip install -q --break-system-packages -r requirements.txt
# Snapshot committed data so a flaky EDGAR fetch/parse can never block deploy.
# If ANY pipeline step fails: clean-restore the snapshot (deleting partial/new
# files too, not just overwriting), skip the rest of the pipeline, and build
# the site from committed data. If the site build itself fails after a
# pipeline run, restore and retry it once from committed data.
DATA_SNAPSHOT="$(mktemp -d)"
cp -a data/. "$DATA_SNAPSHOT/"
restore_data() {
  echo "Data pipeline failed; restoring committed data and building from it"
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
  python3 site/build.py
elif ! python3 site/build.py; then
  restore_data
  python3 site/build.py
fi
