#!/usr/bin/env bash
# Stop your CARLA servers. A server in synchronous mode whose client has gone waits for a tick and ignores SIGTERM.
#
#   ./stop_server.sh [port]      # without a port: every CARLA server you started from CARLA_ROOT
set -uo pipefail
BIN=${CARLA_ROOT:-$HOME/carla-arm/carla_0.9.15}/CarlaUE4/Binaries/Linux/CarlaUE4-Linux-Shipping
pkill -KILL -u "$(id -u)" -f "$BIN.*${1:+-carla-rpc-port=$1}" && echo stopped || echo "no server running"
