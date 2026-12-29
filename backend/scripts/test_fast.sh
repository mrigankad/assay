#!/usr/bin/env bash
# The whole suite in six parts at once. Each run has its own database and upload folder.
# usage (from backend/): bash scripts/test_fast.sh [python]
PY=${1:-python}; I=tests/integration; OUT=$(mktemp -d)
export USE_SQLITE=true QDRANT_MODE=memory REDIS_ENABLED=false INGESTION_MODE=inline ASSAY_LOCAL_COMPUTE=0
run() { "$PY" -m pytest -q --no-header -p no:cacheprovider "${@:2}" > "$OUT/$1.log" 2>&1; }
A="$I/test_api.py"
B="$I/test_pipeline_and_engine.py"
C="$I/test_acl_api.py $I/test_signup_rules.py $I/test_sso.py $I/test_draft_and_history.py"
D="$I/test_connectors.py $I/test_matrix.py $I/test_pages.py"
run unit tests/unit & run api $A & run engine $B & run access $C & run sources $D &
run rest $(ls $I/test_*.py | grep -vxF -f <(printf '%s\n' $A $B $C $D)) &
wait
status=0
for f in unit api engine access sources rest; do
  tail -n 1 "$OUT/$f.log" | sed "s/^/$f: /"
  grep -E "^(FAILED|ERROR) |^E  " "$OUT/$f.log" | cut -c1-200 | head -15
  tail -n 1 "$OUT/$f.log" | grep -qE "failed|error" && status=1
done
exit $status
