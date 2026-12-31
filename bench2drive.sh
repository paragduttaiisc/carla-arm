#!/usr/bin/env bash
# Run Bench2Drive routes with CARLA on this machine, restarting the evaluator when it crashes or gets stuck.
#
#   OUT=~/b2d_test ROUTES=24781,24841 PORT=3000 ./bench2drive.sh          # Bench2Drive's rule-based NPC agent
#   OUT=... AGENT=my_agent.py AGENT_CONFIG=my.json ./bench2drive.sh       # all 220 routes with your agent
#
# Run one evaluation per GPU: after a crash, Bench2Drive kills every CARLA server on the same GPU.
set -euo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
export CARLA_ROOT=${CARLA_ROOT:-$HOME/carla-arm/carla_0.9.15}
B2D=${B2D:-$HOME/Repositories/Bench2Drive}
: "${OUT:?set OUT to a results folder}"
PORT=${PORT:-2000}
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
cd "$B2D"
export PYTHONPATH=$CARLA_ROOT/PythonAPI/carla:leaderboard:scenario_runner:${PYTHONPATH:-}
export SCENARIO_RUNNER_ROOT=scenario_runner LEADERBOARD_ROOT=leaderboard IS_BENCH2DRIVE=True
exec python "$HERE/supervise.py" --log "$OUT/eval.log" --watch "$OUT/live.txt" --stall "${STALL:-300}" -- \
  python -u leaderboard/leaderboard/leaderboard_evaluator.py --routes="${ROUTES_FILE:-leaderboard/data/bench2drive220.xml}" \
  ${ROUTES:+--routes-subset=$ROUTES} --repetitions=1 --track=SENSORS --checkpoint="$OUT/results.json" \
  --debug-checkpoint="$OUT/live.txt" --agent="${AGENT:-leaderboard/leaderboard/autoagents/npc_agent.py}" \
  --agent-config="${AGENT_CONFIG:-}" --debug=0 --resume=True --port="$PORT" --traffic-manager-port=$((PORT + 6000)) --gpu-rank="${GPU:-0}"
