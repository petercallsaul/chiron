#!/usr/bin/env bash
# Antigravity Autonomous Worker Dispatcher
# Validates .antigravity/queue/pending_task.json and triggers Gemini 3.8 Flash worker execution.

set -euo pipefail

SPEC_FILE="${1:-.antigravity/queue/pending_task.json}"
QUEUE_DIR="$(dirname "$SPEC_FILE")"
mkdir -p "$QUEUE_DIR"

if [[ ! -f "$SPEC_FILE" ]]; then
  echo "[ANTIGRAVITY-DISPATCH] Error: Spec file not found at $SPEC_FILE" >&2
  exit 1
fi

# Validate JSON structure using python3
python3 - "$SPEC_FILE" << 'PYEOF'
import json, sys

spec_path = sys.argv[1]
with open(spec_path, "r", encoding="utf-8") as f:
    data = json.load(f)

required = ["target_worker", "execution_mode", "task_id", "operations", "canonical_identifiers", "data_contracts", "algorithm_steps"]
missing = [k for k in required if k not in data]
if missing:
    print(f"[ANTIGRAVITY-DISPATCH] Invalid spec — missing keys: {missing}", file=sys.stderr)
    sys.exit(2)

if data.get("target_worker") == "gpt-oss-120b":
    print("[ABORT] GPT-OSS 120B is strictly blacklisted. Halting dispatch.", file=sys.stderr)
    sys.exit(3)

print(f"[ANTIGRAVITY-DISPATCH] Validated task '{data['task_id']}' -> Target Worker: {data['target_worker']} ({len(data['operations'])} file operation(s))")
PYEOF

# If Antigravity CLI worker binary is installed in PATH, invoke it headlessly
if command -v antigravity-worker >/dev/null 2>&1; then
  echo "[ANTIGRAVITY-DISPATCH] Launching headless Gemini 3.8 Flash worker..."
  antigravity-worker --model "gemini-3.8-flash" --spec "$SPEC_FILE"
else
  echo "[ANTIGRAVITY-DISPATCH] Task queued at $SPEC_FILE (READY_FOR_FLASH_WORKER)"
fi
