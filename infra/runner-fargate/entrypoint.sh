#!/usr/bin/env bash
# Fargate タスクの起動時に実行される。
# Lambda が渡した 1 回限りの登録情報（JIT config）でランナーを起動し、ジョブを 1 件実行したら終了する。
set -euo pipefail

if [ -z "${RUNNER_JIT_CONFIG:-}" ]; then
  echo "RUNNER_JIT_CONFIG がありません（Lambda から起動されていない）" >&2
  exit 1
fi

# 登録情報はジョブの環境変数に残さない
jit="$RUNNER_JIT_CONFIG"
unset RUNNER_JIT_CONFIG

# ジョブが来ないまま待ち続けると課金が続くので、上限時間で打ち切る
# （workflow の timeout-minutes 20 分 + 起動待ちの余裕）
MAX_MINUTES="${RUNNER_MAX_MINUTES:-40}"

echo "runner start: $(date -Is) (max ${MAX_MINUTES} min)"
cd /home/runner/actions-runner
set +e
timeout --signal=TERM "${MAX_MINUTES}m" ./run.sh --jitconfig "$jit"
rc=$?
set -e
if [ "$rc" -eq 124 ]; then
  echo "時間切れ: ${MAX_MINUTES} 分以内にジョブが終わらなかったため停止しました" >&2
fi
echo "runner end: $(date -Is) rc=$rc"
exit "$rc"
