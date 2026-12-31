#!/usr/bin/env bash
# Build box64 and, if CARLA is not there yet, download the official CARLA 0.9.15 server (8.4 GB) and optionally the
# additional maps (7.4 GB: Town06, 07, 11, 12, 13, 15). Needs git, cmake, ninja, gcc and curl; no sudo.
#
#   ./setup_server.sh [--maps]
set -euo pipefail
ROOT=${CARLA_ARM_ROOT:-$HOME/carla-arm}
CARLA_ROOT=${CARLA_ROOT:-$ROOT/carla_0.9.15}
URL=https://downloads.carlasim.com/Linux
mkdir -p "$ROOT/src"

if [ ! -x "$ROOT/src/box64/build/box64" ]; then
  [ -d "$ROOT/src/box64" ] || git -c advice.detachedHead=false clone -q --depth 1 -b v0.4.6 https://github.com/ptitSeb/box64 "$ROOT/src/box64"
  cmake -S "$ROOT/src/box64" -B "$ROOT/src/box64/build" -G Ninja -DARM_DYNAREC=ON -DCMAKE_BUILD_TYPE=RelWithDebInfo
  cmake --build "$ROOT/src/box64/build"
fi
"$ROOT/src/box64/build/box64" --version

if [ ! -e "$CARLA_ROOT/CarlaUE4/Binaries/Linux/CarlaUE4-Linux-Shipping" ]; then
  mkdir -p "$CARLA_ROOT"
  curl -fL "$URL/CARLA_0.9.15.tar.gz" | tar xz -C "$CARLA_ROOT"
fi
if [ "${1:-}" = --maps ] && [ ! -e "$CARLA_ROOT/CarlaUE4/Content/Carla/Maps/Town12" ]; then
  curl -fL "$URL/AdditionalMaps_0.9.15.tar.gz" | tar xz -C "$CARLA_ROOT"
fi
echo "CARLA $(cat "$CARLA_ROOT/VERSION") is in $CARLA_ROOT"
