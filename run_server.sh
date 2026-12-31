#!/usr/bin/env bash
# Run the official x86-64 CARLA 0.9.15 server on aarch64 through box64. Vulkan calls go to the native NVIDIA driver.
#
#   ./run_server.sh [CARLA arguments, e.g. -carla-rpc-port=2100]
set -euo pipefail
CARLA_ROOT=${CARLA_ROOT:-$HOME/carla-arm/carla_0.9.15}
BOX64=${BOX64:-$HOME/carla-arm/src/box64/build/box64}
BOX64_LIBS=${BOX64_LIBS:-$HOME/carla-arm/src/box64/x64lib}
BIN=$CARLA_ROOT/CarlaUE4/Binaries/Linux/CarlaUE4-Linux-Shipping
UE=$CARLA_ROOT/Engine/Binaries/ThirdParty/PhysX3/Linux/x86_64-unknown-linux-gnu

# Only the NVIDIA driver: the other installed Vulkan drivers fail or are slow software renderers.
export VK_ICD_FILENAMES=${VK_ICD_FILENAMES:-/usr/share/vulkan/icd.d/nvidia_icd.json}
export BOX64_LD_LIBRARY_PATH=$(dirname "$BIN"):$UE:$CARLA_ROOT/CarlaUE4/Plugins/Carla/CarlaDependencies/lib:$BOX64_LIBS
# Unreal's lock-free task queue needs x86 memory ordering. Without this, tasks get lost and the server crashes now and then
# (tests/queue_test.c shows it). Level 1 is enough on ARMv8.4 and newer; use 4 on older CPUs.
export BOX64_DYNAREC_STRONGMEM=${BOX64_DYNAREC_STRONGMEM:-1}
export BOX64_LOG=${BOX64_LOG:-1} BOX64_NOBANNER=0
# On a busy port CARLA dies with a segmentation fault instead of a message.
PORT=2000
for arg in "$@"; do case $arg in -carla-rpc-port=*) PORT=${arg#*=} ;; esac; done
if ss -ltn | grep -qE ":($PORT|$((PORT + 1))|$((PORT + 2))) "; then
  echo "Port $PORT, $((PORT + 1)) or $((PORT + 2)) is in use. Stop the other server (./stop_server.sh $PORT) or choose another port." >&2
  exit 1
fi
exec "$BOX64" "$BIN" CarlaUE4 -RenderOffScreen -nosound "$@"
