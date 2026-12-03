#!/bin/sh
# Atomically snapshot the current shell's exported environment for $TMUX_PANE.
# Designed to be called from csh/tcsh precmd or any POSIX shell.

[ -n "${TMUX_PANE:-}" ] || exit 0

if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ -d "${XDG_RUNTIME_DIR}" ] && [ -w "${XDG_RUNTIME_DIR}" ]; then
  _dir="${XDG_RUNTIME_DIR}/tmux-pane-env"
else
  _dir="/tmp/tmux-pane-env-$(id -u)"
fi

umask 077
[ -d "$_dir" ] || mkdir -p "$_dir" 2>/dev/null || exit 0

_file="${_dir}/${TMUX_PANE}.env"
_tmp="${_file}.tmp.$$"

# Prefer NUL-delimited env -0 (handles multiline env vars cleanly); fallback to env
if env -0 > "$_tmp" 2>/dev/null; then
  mv -f "$_tmp" "$_file" 2>/dev/null || rm -f "$_tmp" 2>/dev/null
else
  rm -f "$_tmp" 2>/dev/null
  env > "$_tmp" 2>/dev/null && mv -f "$_tmp" "$_file" 2>/dev/null || rm -f "$_tmp" 2>/dev/null
fi

exit 0
