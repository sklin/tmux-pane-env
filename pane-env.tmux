#!/usr/bin/env sh
# tmux-pane-env: TPM-compatible & standalone tmux plugin entry point.
# Supports single default binding (@pane-env-key) and multiple named profiles (@pane-env-profiles).

CURRENT_DIR="$(cd "$(dirname "$0")" && pwd)"

get_tmux_option() {
  _opt="$1"
  _def="$2"
  _val="$(tmux show-option -gqv "$_opt" 2>/dev/null)"
  if [ -n "$_val" ]; then
    printf '%s' "$_val"
  else
    printf '%s' "$_def"
  fi
}

VIEWER="${CURRENT_DIR}/scripts/show-env.py"
CLEANUP="${CURRENT_DIR}/scripts/cleanup-pane.sh"
DEF_WIDTH="$(get_tmux_option "@pane-env-width" "80%")"
DEF_HEIGHT="$(get_tmux_option "@pane-env-height" "80%")"

# Parse tmux version as major*100 + minor (e.g. 3.8 -> 308, 3.2a -> 302)
VER_RAW="$(tmux -V 2>/dev/null | sed 's/[^0-9.]//g')"
VER_MAJ="$(printf '%s' "$VER_RAW" | cut -d. -f1)"
VER_MIN="$(printf '%s' "$VER_RAW" | cut -d. -f2)"
VER_NUM=$(( ${VER_MAJ:-0} * 100 + ${VER_MIN:-0} ))

# bind_viewer <key> <width> <height> <title> [viewer args...]
bind_viewer() {
  _key="$1"
  _w="$2"
  _h="$3"
  _title="$4"
  shift 4

  if [ "$VER_NUM" -ge 303 ]; then
    tmux bind-key "$_key" display-popup -E -w "$_w" -h "$_h" -b rounded -T " ${_title} " "$VIEWER" "$@"
  elif [ "$VER_NUM" -ge 302 ]; then
    tmux bind-key "$_key" display-popup -E -w "$_w" -h "$_h" "$VIEWER" "$@"
  else
    tmux bind-key "$_key" split-window -v -l 20 "$VIEWER" "$@"
  fi
}

PROFILES="$(get_tmux_option "@pane-env-profiles" "")"
CUSTOM_KEY="$(tmux show-option -gqv "@pane-env-key" 2>/dev/null)"
DEF_COMPACT="$(get_tmux_option "@pane-env-compact" "off")"

# 1. Bind default viewer when no profiles are defined, or if @pane-env-key is explicitly set
if [ -z "$PROFILES" ] || [ -n "$CUSTOM_KEY" ]; then
  KEY="${CUSTOM_KEY:-i}"
  if [ "$DEF_COMPACT" = "on" ] || [ "$DEF_COMPACT" = "1" ] || [ "$DEF_COMPACT" = "true" ]; then
    bind_viewer "$KEY" "$DEF_WIDTH" "$DEF_HEIGHT" "Pane Environment" --compact
  else
    bind_viewer "$KEY" "$DEF_WIDTH" "$DEF_HEIGHT" "Pane Environment"
  fi
fi

# 2. Bind each configured profile
for _p in $PROFILES; do
  _pkey="$(get_tmux_option "@pane-env-profile-${_p}-key" "")"
  [ -n "$_pkey" ] || continue

  _ptitle="$(get_tmux_option "@pane-env-profile-${_p}-title" "Pane Env: ${_p}")"
  _ptools="$(get_tmux_option "@pane-env-profile-${_p}-tools" "")"
  _pvars="$(get_tmux_option "@pane-env-profile-${_p}-vars" "")"
  _pcompact="$(get_tmux_option "@pane-env-profile-${_p}-compact" "on")"
  _pw="$(get_tmux_option "@pane-env-profile-${_p}-width" "$DEF_WIDTH")"
  _ph="$(get_tmux_option "@pane-env-profile-${_p}-height" "$DEF_HEIGHT")"

  if [ "$_pcompact" = "off" ] || [ "$_pcompact" = "0" ] || [ "$_pcompact" = "false" ]; then
    bind_viewer "$_pkey" "$_pw" "$_ph" "$_ptitle" \
      --title "$_ptitle" --tools "$_ptools" --vars "$_pvars"
  else
    bind_viewer "$_pkey" "$_pw" "$_ph" "$_ptitle" \
      --title "$_ptitle" --tools "$_ptools" --vars "$_pvars" --compact
  fi
done

# 3. Register pane-exited cleanup hook (idempotent)
if ! tmux show-hooks -g pane-exited 2>/dev/null | grep -q "cleanup-pane.sh"; then
  tmux set-hook -ag pane-exited "run-shell '\"$CLEANUP\" \"#{hook_pane}\"'"
fi
