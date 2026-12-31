#!/usr/bin/env bash
# Stop your CARLA servers. A server in synchronous mode whose client has gone waits for a tick and ignores SIGTERM.
#
#   ./stop_server.sh [port]      # without a port: every CARLA server you started from CARLA_ROOT
set -uo pipefail
BIN=${CARLA_ROOT:-$HOME/carla-arm/carla_0.9.15}/CarlaUE4/Binaries/Linux/CarlaUE4-Linux-Shipping
PATTERN="$BIN.*${1:+-carla-rpc-port=$1( |\$)}"
PIDS=$(pgrep -u "$(id -u)" -f "$PATTERN") || { echo "no server running"; exit 0; }
kill -KILL $PIDS
# The process looks dead at once, but its other threads need seconds to free a big map. Until then the old server holds
# the port, and a new client can connect to it and wait forever.
for pid in $PIDS; do
  for _ in $(seq 300); do
    [ "$(ls "/proc/$pid/task" 2>/dev/null | wc -l)" -le 1 ] && continue 2
    sleep 0.1
  done
  echo "server $pid is still exiting after 30 s"
  exit 1
done
echo stopped
