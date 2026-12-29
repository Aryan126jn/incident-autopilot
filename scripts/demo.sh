#!/usr/bin/env bash
# The demo: up, break, reset, down. Used by the demo targets in the Makefile.
cd "$(dirname "$0")/.." || exit 1
unset MAKEFLAGS MFLAGS MAKELEVEL REPLAY  # they would leak into the inner make

STATE=.state
PID=$STATE/receiver.pid
LOG=$STATE/receiver.log
MODE=$STATE/demo-mode
TIMES=$STATE/demo-timing.txt
DETAILS=$STATE/demo.log
REPLAY_FILE=demo/replay-payments-bad-image.json
PROM=/api/v1/namespaces/monitoring/services/http:prometheus-server:80/proxy/api/v1/query
mkdir -p "$STATE"

# step <name> <command...>: run quietly, show the time, stop on a failure.
step() {
  local name=$1 start=$SECONDS
  shift
  printf '%-32s' "$name"
  if "$@" >> "$DETAILS" 2>&1 < /dev/null; then
    printf 'OK %4ss\n' "$((SECONDS - start))"
    printf '%-32s %4ss\n' "$name" "$((SECONDS - start))" >> "$TIMES"
  else
    printf 'FAILED\n\n'
    tail -n 30 "$DETAILS"
    exit 1
  fi
}

preflight() {
  make check-env || return 1
  timeout 60 bash -c 'until docker info >/dev/null 2>&1; do sleep 2; done' \
    || { echo "Docker is not running"; return 1; }
  local free
  free=$(awk '/MemAvailable/ {print int($2 / 1024)}' /proc/meminfo)
  echo "Free memory: ${free} MB"
  [ "$free" -ge 1200 ] || { echo "Less than 1200 MB free: close something"; return 1; }
}

# Old exit codes and events misled the agent in the Phase 8 evaluation.
clean_shop() {
  if [ -f "$STATE/chaos-active.json" ]; then python chaos.py --undo || return 1; fi
  local restarts
  restarts=$(kubectl -n shop get pods \
    -o jsonpath='{range .items[*]}{.status.containerStatuses[0].restartCount}{"\n"}{end}' \
    | awk '{sum += $1} END {print sum + 0}')
  echo "Restarts found: $restarts"
  if [ "$restarts" -gt 0 ]; then
    kubectl -n shop delete pods --all --wait || return 1
    for name in payments cart auth; do
      kubectl -n shop rollout status "deployment/$name" --timeout=120s || return 1
    done
  fi
  kubectl -n shop delete events --all
}

# Prometheus must know all 3 services, and no alert may be firing.
quiet_alerts() {
  local query='count(kube_service_info%7Bnamespace%3D%22shop%22%7D)%20unless%20on()%20ALERTS%7Balertstate%3D%22firing%22%7D'
  for _ in $(seq 60); do
    kubectl get --raw "$PROM?query=$query" 2>/dev/null | grep -q '"3"\]' && return 0
    sleep 3
  done
  echo "Prometheus is not ready, or an alert is still firing"
  return 1
}

health_url() {
  python -c 'import yaml; r = yaml.safe_load(open("config.yaml"))["receiver"]; print("http://%s:%s/healthz" % (r["host"], r["port"]))'
}

receiver_answers() { curl -fsS -m 3 "$(health_url)" >/dev/null 2>&1; }

# A process number can be reused after a restart, so check its name as well.
receiver_runs() {
  [ -f "$PID" ] && grep -qa receiver "/proc/$(cat "$PID")/cmdline" 2>/dev/null
}

stop_receiver() {
  if receiver_runs; then
    local pid
    pid=$(cat "$PID")
    kill -TERM -- "-$pid"
    for _ in $(seq 20); do receiver_runs || break; sleep 1; done
    receiver_runs && kill -KILL -- "-$pid"
  fi
  rm -f "$PID"
  return 0
}

start_receiver() {
  stop_receiver
  if receiver_answers; then
    echo "Another receiver is already running. Stop it first (Ctrl+C in its terminal)."
    return 1
  fi
  local args=()
  [ "$(cat "$MODE")" = replay ] && args=("REPLAY=$REPLAY_FILE")
  # setsid keeps it running after this terminal closes.
  PYTHONUNBUFFERED=1 setsid make receiver "${args[@]}" > "$LOG" 2>&1 < /dev/null &
  echo $! > "$PID"
  for _ in $(seq 60); do
    receiver_answers && return 0
    sleep 1
    receiver_runs || break
  done
  echo "The receiver did not start:"
  tail -n 20 "$LOG"
  return 1
}

up() {
  local start=$SECONDS
  : > "$TIMES"
  : > "$DETAILS"
  if [ -n "$DEMO_REPLAY" ]; then echo replay > "$MODE"; else echo live > "$MODE"; fi
  step "Secrets, Docker, memory" preflight
  step "Cluster" make cluster-up
  step "Shop" make shop-up
  step "Monitoring" make monitoring-up
  step "Identities" make rbac-up
  step "Allow and deny matrix" make rbac-check
  step "Clean pods and events" clean_shop
  step "Receiver and Telegram bot" start_receiver
  step "Metrics present, no alerts" quiet_alerts
  printf '%-32s %4ss\n' "TOTAL" "$((SECONDS - start))" | tee -a "$TIMES"
  echo
  echo "READY ($(cat "$MODE") mode)"
  echo "  Break something:  make demo-break"
  echo "  Start again:      make demo-reset"
  echo "  Stop everything:  make demo-down"
  echo "  Receiver log:     tail -f $LOG"
  echo "  Memory sizing uses the observed peak once pods have 10 minutes of history."
}

break_it() {
  receiver_runs && receiver_answers || { echo "The demo is not running: make demo"; exit 1; }
  if [ -f "$STATE/chaos-active.json" ]; then
    echo "The last fault was not cleaned up yet: make demo-reset"
    exit 1
  fi
  local args=()
  if [ "$(cat "$MODE")" = replay ]; then
    echo "Replay mode: the fault always matches the recorded answer"
    args=(--fault 2 --service payments)
  else
    [ -n "$FAULT" ] && args+=(--fault "$FAULT")
    [ -n "$SERVICE" ] && args+=(--service "$SERVICE")
  fi
  python chaos.py "${args[@]}" || exit 1
  echo
  echo "Watch your phone. The alert needs a bit more than 1 minute, because a"
  echo "problem must last before it counts. Then the proposal follows."
  echo "  Pods:  kubectl -n shop get pods -w"
  echo "  Log:   tail -f $LOG"
}

reset() {
  [ -f "$MODE" ] || { echo "The demo was not started: make demo"; exit 1; }
  : > "$DETAILS"
  step "Repair and clean the shop" clean_shop
  step "Alerts have ended" quiet_alerts
  step "New receiver, nothing pending" start_receiver
  echo "READY for the next make demo-break"
}

down() {
  : > "$DETAILS"
  step "Stop the receiver" stop_receiver
  step "Stop the cluster" k3d cluster stop autopilot
  echo "Stopped. 'make demo' starts it again."
}

case "$1" in
  up) up ;;
  break) break_it ;;
  reset) reset ;;
  down) down ;;
  *) echo "Usage: $0 up|break|reset|down"; exit 2 ;;
esac
