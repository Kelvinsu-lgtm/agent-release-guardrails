#!/bin/sh
# Run the builder (Codex CLI) non-interactively on a task file and leave markers so an
# orchestrator can tell "running", "finished", and "crashed" apart after an interruption.
#
# Usage: workflow/run-builder.example.sh <work-dir> <task-file>
set -eu
WORK="$1"; TASK="$2"
cd "$WORK"
rm -f builder.done
date -u +%Y-%m-%dT%H:%M:%SZ > builder.started
# workspace-write: the builder may write inside the work dir only; it has no network.
if codex exec --skip-git-repo-check -s workspace-write "$(cat "$TASK")" > builder.out 2>&1; then
  echo ok > builder.done
else
  echo "failed:$?" > builder.done
fi
