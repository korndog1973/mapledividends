#!/usr/bin/env bash
# MapleDividends build: refresh data from SEC EDGAR, parse, generate static site into dist/
# Usage: ./build.sh            (full: fetch + parse + build)
#        SKIP_FETCH=1 ./build.sh  (rebuild site from cached data)
set -euo pipefail
cd "$(dirname "$0")"
python3 -m pip install -q -r requirements.txt 2>/dev/null || python3 -m pip install -q --break-system-packages -r requirements.txt
# Snapshot committed data so a flaky EDGAR fetch/parse can never block deploy:
# on any pipeline failure, restore the snapshot and build the site from it.
DATA_SNAPSHOT="$(mktemp -d)"
cp -a data/. "$DATA_SNAPSHOT/"
restore_data() { echo "Data pipeline failed; restoring committed data and building from it"; cp -a "$DATA_SNAPSHOT/." data/; }
if [ -z "${SKIP_FETCH:-}" ]; then
  if ls pipeline/issuers_*.xlsx >/dev/null 2>&1; then python3 pipeline/universe.py || restore_data; else echo "No TSX issuer list (internal file); using committed data/universe.json"; fi
  python3 pipeline/fetch_edgar.py || restore_data
  DATASET=us MAXDOCS=24 python3 pipeline/fetch_edgar.py || restore_data   # Stars & Syrup (U.S. section)
fi
python3 pipeline/parse.py || restore_data
python3 pipeline/bigpayers.py || restore_data   # TD/ENB/CNR/FTS/EMA sentence patterns the generic parser misses
DATASET=us python3 pipeline/parse.py || restore_data
python3 site/build.py
