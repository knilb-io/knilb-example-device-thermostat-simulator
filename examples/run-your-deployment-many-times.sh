#!/bin/sh
# Run one deployment as a series: set the simulator's run, then start the test run.
#
#   examples/run-your-deployment-many-times.sh [--fast] [simulator URL] [first run] [last run]
#
# The defaults are http://localhost:8000, 1 and 25. The script waits between runs, to
# stay within the rate limits of the Knilb API: 20 minutes for the fine sweep, which
# makes the most calls, and 5 for the other plans. It knows them by their names, so a
# plan you renamed gets the 20 minutes. --fast leaves the waits out. The script shows
# the plan and how long the series takes, and asks before it starts.
#
# Run it on the machine the deployment is assigned to, signed in with
# `knilb auth login`. It stops at the first command that fails.
set -eu

runs_in_series=25

usage() {
  echo "Usage: $0 [--fast] [simulator URL] [first run] [last run]"
  echo "--fast runs the series with no pause between runs."
  echo "Runs are whole numbers from 1 to $runs_in_series."
}

# 1 run, 2 runs
count() {
  if [ "$1" -eq 1 ]; then echo "1 $2"; else echo "$1 $2s"; fi
}

# 45 minutes, 2 hours, 1 hour 35 minutes
duration() {
  if [ "$1" -lt 60 ]; then
    count "$1" minute
  elif [ $(($1 % 60)) -eq 0 ]; then
    count $(($1 / 60)) hour
  else
    echo "$(count $(($1 / 60)) hour) $(count $(($1 % 60)) minute)"
  fi
}

# The time of day after the pause: macOS's date, then everyone else's.
after_pause() {
  date -v+${pause_minutes}M +%H:%M 2>/dev/null ||
    date -d "+$pause_minutes minutes" +%H:%M
}

is_run() {
  case $1 in
    '' | 0* | *[!0-9]* | ???*) return 1 ;;
  esac
  [ "$1" -le "$runs_in_series" ]
}

fast=
simulator=
first=
last=
for argument; do
  case $argument in
    --fast) fast=yes ;;
    -h | --help)
      usage
      exit 0
      ;;
    -*)
      usage >&2
      exit 2
      ;;
    *)
      if [ -z "$simulator" ]; then
        simulator=$argument
      elif [ -z "$first" ]; then
        first=$argument
      elif [ -z "$last" ]; then
        last=$argument
      else
        usage >&2
        exit 2
      fi
      ;;
  esac
done
simulator=${simulator:-http://localhost:8000}
first=${first:-1}
last=${last:-$runs_in_series}
if ! is_run "$first" || ! is_run "$last" || [ "$first" -gt "$last" ]; then
  usage >&2
  exit 2
fi

# The deployment this machine runs, and its plan.
status=$(knilb status 2>&1) || true
plan=$(printf '%s\n' "$status" | sed -n 's/^  Plan:  *//p')
deployment=$(printf '%s\n' "$status" | sed -n 's/^  Deployment:  *\(.*\) ([^ ]*)$/\1/p')
if [ -z "$plan" ] || [ "$plan" = - ]; then
  {
    echo "Can't tell which plan this machine runs. \`knilb status\` said:"
    printf '%s\n' "$status" | sed -e '/^$/d' -e 's/^/  /'
    echo "Nothing was started."
  } >&2
  exit 1
fi

# How long to wait depends on how many calls the plan makes. Knilb names a plan after
# its file's title. A name with something added at the end still counts.
known_plan=yes
case $plan in
  'Thermostat fine sweep'*) pause_minutes=20 ;;
  'Thermostat temperature check'* | 'Thermostat temperature soak'* | \
    'Thermostat setpoint hold'* | 'Thermostat setpoint sweep'* | \
    'Thermostat sweep with room checks'* | 'Thermostat setpoint step'* | \
    'Thermostat guard band'* | 'Thermostat airflow check'* | \
    'Thermostat fan grid'*) pause_minutes=5 ;;
  *)
    pause_minutes=20
    known_plan=
    ;;
esac

total=$((last - first + 1))
series=$(count "$total" run)
paused_time=$(duration $(((total - 1) * pause_minutes)))

echo
echo "Plan:        $plan"
echo "Deployment:  $deployment"
echo "Simulator:   $simulator"
if [ "$total" -eq 1 ]; then
  echo "Run:         $first"
else
  echo "Runs:        $first to $last"
  echo
  if [ -z "$fast" ]; then
    echo "This series is slowed down to stay within the rate limits of the Knilb API."
    echo "The script waits $pause_minutes minutes between runs, so $series take about $paused_time."
    if [ -z "$known_plan" ]; then
      echo "It doesn't know a plan with this name, so it waits as long as it does for"
      echo "the longest plan, the fine sweep."
    fi
    echo "Keep this terminal open and the computer awake. Press Ctrl+C to stop."
  else
    echo "Fast mode: there is no pause between runs. If the series reaches the rate"
    echo "limits of the Knilb API, some runs may be missing from your results. To stay"
    echo "within them, leave out --fast: $series then take about $paused_time."
  fi
fi
echo
printf 'Start? [y/N] '
read -r answer || answer=
case $answer in
  y | Y | yes | Yes | YES) ;;
  *)
    echo "Nothing was started."
    exit 1
    ;;
esac

run=$first
stopped() {
  echo
  echo "Stopped at run $run. To carry on from there:"
  echo "  $0 ${fast:+--fast }$simulator $run $last"
}
trap stopped EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

while :; do
  echo
  echo "Run $run of $last"
  curl -sSf -o /dev/null -X PUT "$simulator/simulator" \
    -H 'Content-Type: application/json' -d "{\"run\": $run}"
  knilb run
  [ "$run" -lt "$last" ] || break
  run=$((run + 1))
  if [ -z "$fast" ]; then
    left=$(duration $(((last - run + 1) * pause_minutes)))
    echo "Waiting $pause_minutes minutes. Run $run starts at $(after_pause). About $left left."
    sleep $((pause_minutes * 60))
  fi
done

trap - EXIT
echo
echo "Done: $series. Open the deployment's Trends tab in Knilb to see the results."
echo "To add $total more, run this script again."
