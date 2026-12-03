#!/usr/bin/env sh
# Zero-trace uninstaller for tmux-pane-env.
set -eu

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
TARGET_DIR="${HOME}/.tmux/plugins/tmux-pane-env"
KEEP_FILES=0

usage() {
  cat <<EOF
Usage: $(basename "$0") [options]
  --dir <path>    Plugin directory to remove (default: ~/.tmux/plugins/tmux-pane-env)
  --keep-files    Remove rc hooks & temp snapshots only; keep plugin directory
  -h, --help      Show this help
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --dir)
      [ $# -ge 2 ] || { echo "Error: --dir requires a path" >&2; exit 1; }
      TARGET_DIR="$2"
      shift 2
      ;;
    --keep-files)
      KEEP_FILES=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

MARKER_START="# >>> tmux-pane-env >>>"
MARKER_END="# <<< tmux-pane-env <<<"

remove_block() {
  _rc="$1"
  [ -f "$_rc" ] || return 0
  grep -q "$MARKER_START" "$_rc" 2>/dev/null || return 0

  _tmp="${_rc}.tpe-tmp.$$"
  awk -v s="$MARKER_START" -v e="$MARKER_END" '
    $0 == s { skip = 1; next }
    $0 == e { skip = 0; next }
    !skip { print }
  ' "$_rc" > "$_tmp"
  # Write through symlinks so dotfiles managed via symlinks stay intact
  cat "$_tmp" > "$_rc"
  rm -f "$_tmp"
  echo "[OK] Cleaned $_rc"
}

for _rc in \
  "${HOME}/.tmux.conf" \
  "${HOME}/.config/tmux/tmux.conf" \
  "${HOME}/.bashrc" \
  "${HOME}/.zshrc" \
  "${HOME}/.tcshrc" \
  "${HOME}/.cshrc"; do
  remove_block "$_rc"
done

# Clean snapshot directories
if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ -d "${XDG_RUNTIME_DIR}/tmux-pane-env" ]; then
  rm -rf "${XDG_RUNTIME_DIR}/tmux-pane-env"
  echo "[OK] Removed ${XDG_RUNTIME_DIR}/tmux-pane-env"
fi
if [ -d "/tmp/tmux-pane-env-$(id -u)" ]; then
  rm -rf "/tmp/tmux-pane-env-$(id -u)"
  echo "[OK] Removed /tmp/tmux-pane-env-$(id -u)"
fi

# Remove plugin directory if requested
if [ "$KEEP_FILES" -eq 0 ] && [ -d "$TARGET_DIR" ]; then
  rm -rf "$TARGET_DIR"
  echo "[OK] Removed $TARGET_DIR"
fi

echo "Uninstalled cleanly. Reload tmux (tmux source-file ~/.tmux.conf) and open a new shell."
