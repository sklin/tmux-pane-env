#!/usr/bin/env sh
# One-command idempotent installer for tmux-pane-env (bash / zsh / csh / tcsh).
set -eu

SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
TARGET_DIR="${HOME}/.tmux/plugins/tmux-pane-env"
TOUCH_RC=1

usage() {
  cat <<EOF
Usage: $(basename "$0") [options]
  --dir <path>   Install directory (default: ~/.tmux/plugins/tmux-pane-env)
  --no-rc        Copy files only; do not edit ~/.tmux.conf or shell rc files
  -h, --help     Show this help
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --dir)
      [ $# -ge 2 ] || { echo "Error: --dir requires a path" >&2; exit 1; }
      TARGET_DIR="$2"
      shift 2
      ;;
    --no-rc)
      TOUCH_RC=0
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

# 1. Copy plugin files to target directory (if different from source)
mkdir -p "$TARGET_DIR"
SRC_REAL="$(cd "$SRC_DIR" && pwd -P)"
DST_REAL="$(cd "$TARGET_DIR" && pwd -P)"

if [ "$SRC_REAL" != "$DST_REAL" ]; then
  mkdir -p "$TARGET_DIR/hooks" "$TARGET_DIR/scripts"
  cp -f "$SRC_DIR/pane-env.tmux" "$SRC_DIR/install.sh" "$SRC_DIR/uninstall.sh" "$SRC_DIR/README.md" "$TARGET_DIR/"
  cp -f "$SRC_DIR/hooks/shell-hook.sh" "$SRC_DIR/hooks/shell-hook.csh" "$TARGET_DIR/hooks/"
  cp -f "$SRC_DIR/scripts/save-snapshot.sh" "$SRC_DIR/scripts/cleanup-pane.sh" "$SRC_DIR/scripts/show-env.py" "$TARGET_DIR/scripts/"
fi

chmod +x \
  "$TARGET_DIR/pane-env.tmux" \
  "$TARGET_DIR/install.sh" \
  "$TARGET_DIR/uninstall.sh" \
  "$TARGET_DIR/scripts/save-snapshot.sh" \
  "$TARGET_DIR/scripts/cleanup-pane.sh" \
  "$TARGET_DIR/scripts/show-env.py"

echo "[OK] Installed files to: $TARGET_DIR"

if [ "$TOUCH_RC" -eq 0 ]; then
  echo "[INFO] --no-rc specified; skipped editing rc files."
  exit 0
fi

upsert_block() {
  _rc="$1"
  _content="$2"
  _tmp="${_rc}.tpe-tmp.$$"

  if [ -f "$_rc" ]; then
    awk -v s="$MARKER_START" -v e="$MARKER_END" '
      $0 == s { skip = 1; next }
      $0 == e { skip = 0; next }
      !skip { print }
    ' "$_rc" > "$_tmp"
  else
    : > "$_tmp"
  fi

  {
    printf '\n%s\n' "$MARKER_START"
    printf '%s\n' "$_content"
    printf '%s\n' "$MARKER_END"
  } >> "$_tmp"

  # Write through symlinks so dotfiles managed via symlinks stay intact
  cat "$_tmp" > "$_rc"
  rm -f "$_tmp"
  echo "[OK] Updated $_rc"
}

# 2. Configure tmux.conf
TMUX_CONF="${HOME}/.tmux.conf"
if [ ! -f "$TMUX_CONF" ] && [ -f "${HOME}/.config/tmux/tmux.conf" ]; then
  TMUX_CONF="${HOME}/.config/tmux/tmux.conf"
fi

if [ -f "$TMUX_CONF" ] && grep -q "tmux-pane-env" "$TMUX_CONF" && ! grep -q "$MARKER_START" "$TMUX_CONF"; then
  echo "[SKIP] $TMUX_CONF already references tmux-pane-env"
else
  upsert_block "$TMUX_CONF" "if-shell '[ -x \"$TARGET_DIR/pane-env.tmux\" ]' 'run-shell \"$TARGET_DIR/pane-env.tmux\"'"
fi

# 3. Configure bash / zsh / csh / tcsh hooks (only for rc files that already exist)
SH_SNIPPET="[ -r \"$TARGET_DIR/hooks/shell-hook.sh\" ] && . \"$TARGET_DIR/hooks/shell-hook.sh\""
CSH_SNIPPET="setenv TMUX_PANE_ENV_DIR \"$TARGET_DIR\"
if ( -r \"$TARGET_DIR/hooks/shell-hook.csh\" ) source \"$TARGET_DIR/hooks/shell-hook.csh\""

for _sh_rc in "${HOME}/.bashrc" "${HOME}/.zshrc"; do
  if [ -f "$_sh_rc" ]; then
    upsert_block "$_sh_rc" "$SH_SNIPPET"
  fi
done

for _csh_rc in "${HOME}/.tcshrc" "${HOME}/.cshrc"; do
  if [ -f "$_csh_rc" ]; then
    upsert_block "$_csh_rc" "$CSH_SNIPPET"
  fi
done

echo ""
echo "Done! Next steps:"
echo "  1. Reload tmux config:  tmux source-file $TMUX_CONF"
echo "  2. Reload your shell (or open a new pane)"
echo "  3. Press <Prefix> + i to inspect the current pane's live environment"
