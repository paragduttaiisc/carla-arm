#!/usr/bin/env bash
# Stop your CARLA servers. A server in synchronous mode whose client has gone waits for a tick and ignores SIGTERM.
#
#   ./stop_server.sh [port]      # without a port: every CARLA server you started from CARLA_ROOT
set -uo pipefail
BIN=${CARLA_ROOT:-$HOME/carla-arm/carla_0.9.15}/CarlaUE4/Binaries/Linux/CarlaUE4-Linux-Shipping
PATTERN="$BIN.*${1:+-carla-rpc-port=$1( |\$)}"
pkill -KILL -u "$(id -u)" -f "$PATTERN" || { echo "no server running"; exit 0; }
# A big map takes seconds to free; until then the old server still holds the port and a new client can connect to it.
for _ in $(seq 60); do pgrep -u "$(id -u)" -f "$PATTERN" > /dev/null || { echo stopped; exit 0; }; sleep 0.5; done
echo "server still exiting after 30 s"
exit 1
