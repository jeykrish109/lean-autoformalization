#!/usr/bin/env bash
set -euo pipefail
if [[ $# != 1 || ! -f "$1" ]]; then
  echo "Usage: run_lean.sh FILE.lean" >&2
  exit 2
fi
root=$(cd "$(dirname "$0")/.." && pwd)
PYTHONPATH="$root/backend" python3 - "$root/lean-sandbox/projects" "$1" <<'PY'
import sys
from pathlib import Path
from app.services.lean_process import execute
r = execute(Path(sys.argv[2]).read_text(encoding="utf8"), sys.argv[1], "Input.lean")
sys.stdout.write(r.stdout)
sys.stderr.write(r.stderr)
sys.exit(r.returncode)
PY
