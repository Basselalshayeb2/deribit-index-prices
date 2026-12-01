#!/usr/bin/env bash
set -euo pipefail

python -m app.init_db
python -m uvicorn app.api:create_app --factory --host 0.0.0.0 &
api_pid=$!
python -m app.worker &
worker_pid=$!

# Forward shutdown and wait for both processes to exit.
stop_children() {
    kill -TERM "$api_pid" "$worker_pid" 2>/dev/null || true
    wait "$api_pid" "$worker_pid" 2>/dev/null || true
}

trap 'stop_children; exit 0' TERM INT
status=0
wait -n "$api_pid" "$worker_pid" || status=$?
stop_children
exit "$status"
