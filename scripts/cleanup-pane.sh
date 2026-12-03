#!/bin/sh
# Remove snapshot file when a tmux pane exits (invoked via pane-exited hook).

_pane_id="${1:-}"
[ -n "$_pane_id" ] || exit 0

if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ -d "${XDG_RUNTIME_DIR}" ]; then
  rm -f "${XDG_RUNTIME_DIR}/tmux-pane-env/${_pane_id}.env" 2>/dev/null
fi
rm -f "/tmp/tmux-pane-env-$(id -u)/${_pane_id}.env" 2>/dev/null
exit 0
