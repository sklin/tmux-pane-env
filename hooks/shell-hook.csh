# tmux-pane-env shell hook for csh / tcsh
# Source this file from ~/.cshrc or ~/.tcshrc:
#   if ( -r "$HOME/.tmux/plugins/tmux-pane-env/hooks/shell-hook.csh" ) \
#     source "$HOME/.tmux/plugins/tmux-pane-env/hooks/shell-hook.csh"
#
# Optional: setenv TMUX_PANE_ENV_DIR /custom/path/to/tmux-pane-env

if ( $?TMUX_PANE ) then
  set _tpe_saver = ""
  if ( $?TMUX_PANE_ENV_DIR ) then
    if ( -x "$TMUX_PANE_ENV_DIR/scripts/save-snapshot.sh" ) then
      set _tpe_saver = "$TMUX_PANE_ENV_DIR/scripts/save-snapshot.sh"
    endif
  endif
  if ( "$_tpe_saver" == "" && -x "$HOME/.tmux/plugins/tmux-pane-env/scripts/save-snapshot.sh" ) then
    set _tpe_saver = "$HOME/.tmux/plugins/tmux-pane-env/scripts/save-snapshot.sh"
  endif
  if ( "$_tpe_saver" == "" && -x "$HOME/.local/share/tmux-pane-env/scripts/save-snapshot.sh" ) then
    set _tpe_saver = "$HOME/.local/share/tmux-pane-env/scripts/save-snapshot.sh"
  endif

  if ( "$_tpe_saver" != "" ) then
    # Snapshot immediately (also provides initial capture on plain csh without precmd)
    /bin/sh "$_tpe_saver"

    # In tcsh, update automatically before every prompt without clobbering existing precmd
    if ( $?tcsh ) then
      set _tpe_old_precmd = "`alias precmd`"
      if ( "$_tpe_old_precmd" == "" ) then
        alias precmd "/bin/sh '$_tpe_saver'"
      else if ( "$_tpe_old_precmd" !~ "*save-snapshot.sh*" ) then
        alias precmd "${_tpe_old_precmd}; /bin/sh '$_tpe_saver'"
      endif
      unset _tpe_old_precmd
    endif
  endif
  unset _tpe_saver
endif
