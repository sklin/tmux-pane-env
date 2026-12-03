# tmux-pane-env shell hook for bash & zsh
# Source this file from ~/.bashrc or ~/.zshrc:
#   [ -r "$HOME/.tmux/plugins/tmux-pane-env/hooks/shell-hook.sh" ] && \
#     source "$HOME/.tmux/plugins/tmux-pane-env/hooks/shell-hook.sh"

# Only activate inside tmux
[ -n "${TMUX_PANE:-}" ] || return 0

_tmux_pane_env_snapshot() {
  local _rc=$?
  [ -n "${TMUX_PANE:-}" ] || return $_rc

  local _dir
  if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ -d "${XDG_RUNTIME_DIR}" ] && [ -w "${XDG_RUNTIME_DIR}" ]; then
    _dir="${XDG_RUNTIME_DIR}/tmux-pane-env"
  else
    _dir="/tmp/tmux-pane-env-$(id -u)"
  fi

  if [ ! -d "$_dir" ]; then
    ( umask 077 && mkdir -p "$_dir" ) 2>/dev/null || return $_rc
  fi

  local _file="${_dir}/${TMUX_PANE}.env"
  local _tmp="${_file}.tmp.$$"

  if ( umask 077 && env -0 > "$_tmp" ) 2>/dev/null; then
    mv -f "$_tmp" "$_file" 2>/dev/null || rm -f "$_tmp" 2>/dev/null
  else
    rm -f "$_tmp" 2>/dev/null
  fi

  return $_rc
}

# Capture immediately once on source
_tmux_pane_env_snapshot

if [ -n "${BASH_VERSION:-}" ]; then
  # Bash: append to PROMPT_COMMAND (supports both array in bash 5.1+ and string)
  if declare -p PROMPT_COMMAND 2>/dev/null | grep -q 'declare -a'; then
    _tpe_found=0
    for _tpe_item in "${PROMPT_COMMAND[@]}"; do
      case "$_tpe_item" in
        *_tmux_pane_env_snapshot*) _tpe_found=1; break ;;
      esac
    done
    if [ "$_tpe_found" -eq 0 ]; then
      PROMPT_COMMAND+=(_tmux_pane_env_snapshot)
    fi
    unset _tpe_found _tpe_item
  else
    case ";${PROMPT_COMMAND:-};" in
      *"_tmux_pane_env_snapshot"*) ;;
      *) PROMPT_COMMAND="_tmux_pane_env_snapshot${PROMPT_COMMAND:+; $PROMPT_COMMAND}" ;;
    esac
  fi
elif [ -n "${ZSH_VERSION:-}" ]; then
  # Zsh: register via standard add-zsh-hook (idempotent)
  autoload -Uz add-zsh-hook
  add-zsh-hook precmd _tmux_pane_env_snapshot
fi
