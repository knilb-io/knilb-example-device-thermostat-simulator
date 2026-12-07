#!/bin/sh
# Run one deployment as a series: set the simulator's run, then start the test run.
#
#   examples/run-series.sh [simulator URL] [first run] [last run]
#
# The defaults are http://localhost:8000, 1 and 40. Run it on the machine the
# deployment is assigned to. It stops at the first command that fails; to carry on
# from there, give that run as the first run.
set -eu

simulator=${1:-http://localhost:8000}
run=${2:-1}
last=${3:-40}

while [ "$run" -le "$last" ]; do
  echo "Run $run of $last"
  curl -sSf -o /dev/null -X PUT "$simulator/simulator/run" \
    -H 'Content-Type: application/json' -d "{\"run\": $run}"
  knilb run
  run=$((run + 1))
done
