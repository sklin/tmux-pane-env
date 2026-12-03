#!/usr/bin/env python3
"""tmux-pane-env viewer: inspect a tmux pane's live environment & tool versions.

Uses a hybrid resolution strategy:
  1. Foreground child process /proc/<tpgid>/environ (when a child is active)
  2. Per-pane shell hook snapshot in $XDG_RUNTIME_DIR or /tmp (live bash/zsh/tcsh env)
  3. Fallback to /proc/<pane_pid>/environ (initial pane environment)
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import curses
import os
import shutil
import subprocess
import sys
import unicodedata

DEFAULT_TOOLS = "python3 python pip node rustc gcc"
DEFAULT_VARS = (
    "VIRTUAL_ENV CONDA_DEFAULT_ENV PYENV_VERSION PYTHONPATH "
    "NVM_BIN RUSTUP_TOOLCHAIN CUDA_VISIBLE_DEVICES HTTP_PROXY HTTPS_PROXY"
)


def run_tmux(*args):
    res = subprocess.run(
        ["tmux", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return res.returncode, res.stdout.strip(), res.stderr.strip()


def get_tmux_option(name, default):
    rc, out, _ = run_tmux("show-option", "-gqv", name)
    if rc == 0 and out:
        return out
    return default


def get_target_pane_info(explicit_pane=None):
    fmt = "#{pane_active}\t#{pane_id}\t#{pane_pid}\t#{pane_current_command}\t#{pane_current_path}\t#{session_name}:#{window_index}.#{pane_index}"

    if explicit_pane:
        rc, out, _ = run_tmux("list-panes", "-a", "-F", fmt)
        if rc == 0 and out:
            for line in out.splitlines():
                parts = line.split("\t")
                if len(parts) >= 6 and (parts[1] == explicit_pane or parts[5] == explicit_pane):
                    return {
                        "pane_id": parts[1],
                        "pane_pid": int(parts[2]) if parts[2].isdigit() else 0,
                        "cmd": parts[3],
                        "cwd": parts[4],
                        "target": parts[5],
                    }

    rc_c, client_sess, _ = run_tmux("display-message", "-p", "#{client_session}")
    cmd = ["list-panes"]
    if rc_c == 0 and client_sess:
        cmd.extend(["-t", f"={client_sess}"])
    cmd.extend(["-F", fmt])

    rc, out, _ = run_tmux(*cmd)
    if rc == 0 and out:
        fallback = None
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) >= 6:
                info = {
                    "pane_id": parts[1],
                    "pane_pid": int(parts[2]) if parts[2].isdigit() else 0,
                    "cmd": parts[3],
                    "cwd": parts[4],
                    "target": parts[5],
                }
                if parts[0] == "1":
                    return info
                if fallback is None:
                    fallback = info
        if fallback:
            return fallback

    return {
        "pane_id": os.environ.get("TMUX_PANE", ""),
        "pane_pid": 0,
        "cmd": "",
        "cwd": os.getcwd(),
        "target": "unknown",
    }


def parse_environ_bytes(raw):
    env = {}
    if not raw:
        return env
    if b"\x00" in raw:
        entries = raw.split(b"\x00")
    else:
        entries = raw.splitlines()
    for entry in entries:
        if not entry or b"=" not in entry:
            continue
        k, v = entry.split(b"=", 1)
        try:
            env[k.decode("utf-8", "replace")] = v.decode("utf-8", "replace")
        except Exception:
            pass
    return env


def read_proc_environ(pid):
    if not pid or pid <= 0:
        return None
    try:
        with open(f"/proc/{pid}/environ", "rb") as f:
            data = f.read()
        env = parse_environ_bytes(data)
        return env if env else None
    except OSError:
        return None


def get_foreground_tpgid(pid):
    if not pid or pid <= 0:
        return 0
    try:
        with open(f"/proc/{pid}/stat", "r", encoding="utf-8", errors="replace") as f:
            stat = f.read()
        rparen = stat.rfind(")")
        if rparen == -1:
            return 0
        fields = stat[rparen + 2 :].split()
        # After comm: state(0) ppid(1) pgrp(2) session(3) tty_nr(4) tpgid(5)
        if len(fields) > 5 and fields[5].lstrip("-").isdigit():
            tpgid = int(fields[5])
            return tpgid if tpgid > 0 else 0
    except OSError:
        pass
    return 0


def read_snapshot_file(pane_id):
    if not pane_id:
        return None
    candidates = []
    xdg = os.environ.get("XDG_RUNTIME_DIR", "")
    if xdg:
        candidates.append(os.path.join(xdg, "tmux-pane-env", f"{pane_id}.env"))
    candidates.append(os.path.join(f"/tmp/tmux-pane-env-{os.getuid()}", f"{pane_id}.env"))

    for path in candidates:
        if os.path.isfile(path):
            try:
                with open(path, "rb") as f:
                    env = parse_environ_bytes(f.read())
                if env:
                    return env, path
            except OSError:
                continue
    return None


def resolve_pane_env(pane_info):
    pane_id = pane_info["pane_id"]
    pane_pid = pane_info["pane_pid"]

    # 1. If a foreground child process is running, its /proc/<tpgid>/environ has live exported vars
    tpgid = get_foreground_tpgid(pane_pid)
    if tpgid and tpgid != pane_pid:
        fg_env = read_proc_environ(tpgid)
        if fg_env:
            return fg_env, f"/proc fg (pid {tpgid})"

    # 2. Prefer live snapshot written by shell hook (bash/zsh/csh/tcsh)
    snap = read_snapshot_file(pane_id)
    if snap:
        env, _ = snap
        return env, "shell hook snapshot"

    # 3. Fallback to initial /proc/<pane_pid>/environ
    init_env = read_proc_environ(pane_pid)
    if init_env:
        return init_env, "/proc initial env (install shell hook for live updates)"

    return dict(os.environ), "fallback (popup env)"


def parse_tool_spec(spec):
    """Parse tool spec:
      'python3'      -> ('python3', ['--version'])  (or smart default for go/java/tmux)
      'mytool:'      -> ('mytool', [])              (which only; never execute)
      'mytool:-V'    -> ('mytool', ['-V'])          (custom version flag)
    """
    if ":" in spec:
        tool, flag = spec.split(":", 1)
        flags = [flag] if flag else []
        return tool, flags

    defaults = {
        "go": ["version"],
        "java": ["-version"],
        "tmux": ["-V"],
    }
    return spec, defaults.get(spec, ["--version"])


def probe_tool(spec, env):
    tool, flag_candidates = parse_tool_spec(spec)
    if not tool:
        return {"tool": spec, "path": None, "version": None}

    path_var = env.get("PATH", "")
    resolved = shutil.which(tool, path=path_var)
    if not resolved:
        return {"tool": tool, "path": None, "version": None}

    version = ""
    for flag in flag_candidates:
        try:
            res = subprocess.run(
                [resolved, flag],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=1.5,
            )
            if res.returncode != 0:
                continue
            combined = (res.stdout or "") + "\n" + (res.stderr or "")
            for line in combined.splitlines():
                line = line.strip()
                if line:
                    version = line
                    break
            if version:
                break
        except Exception:
            pass

    return {"tool": tool, "path": resolved, "version": version}


def probe_tools(tools, env):
    if not tools:
        return []
    with ThreadPoolExecutor(max_workers=min(8, len(tools))) as ex:
        return list(ex.map(lambda t: probe_tool(t, env), tools))


def char_width(ch):
    if unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("F", "W") else 1


def truncate_display(text, max_width):
    if max_width <= 0:
        return ""
    out = []
    width = 0
    for ch in text:
        w = char_width(ch)
        if width + w > max_width:
            if max_width >= 2 and out:
                while out and width + 1 > max_width:
                    width -= char_width(out.pop())
                out.append("…")
            break
        out.append(ch)
        width += w
    return "".join(out)


def safe_addstr(win, y, x, text, attr=0):
    h, w = win.getmaxyx()
    if y < 0 or y >= h or x >= w:
        return
    avail = w - x - (1 if y == h - 1 else 0)
    if avail <= 0:
        return
    try:
        win.addstr(y, x, truncate_display(text, avail), attr)
    except curses.error:
        pass


def build_items(pane_info, source, env, tool_results, key_vars, expand_path, show_all_env, compact, query):
    q = query.lower().strip()
    items = []

    def add_section(title):
        items.append({"kind": "section", "text": title, "copy": ""})

    # Tools section
    matched_tools = []
    for t in tool_results:
        line_search = f"{t['tool']} {t['path'] or ''} {t['version'] or ''}".lower()
        if not q or q in line_search:
            matched_tools.append(t)
    if matched_tools:
        add_section("Tools")
        for t in matched_tools:
            if t["path"]:
                ver = f"  ({t['version']})" if t["version"] else ""
                items.append(
                    {
                        "kind": "tool_ok",
                        "label": t["tool"],
                        "text": f"  {t['tool']:<12} {t['path']}{ver}",
                        "copy": t["path"],
                    }
                )
            else:
                items.append(
                    {
                        "kind": "tool_miss",
                        "label": t["tool"],
                        "text": f"  {t['tool']:<12} (not found)",
                        "copy": "",
                    }
                )

    # Highlighted variables section
    matched_key_vars = []
    for v in key_vars:
        val = env.get(v)
        # In compact/profile mode, show unset requested vars explicitly so user knows they are unset
        if val is None and not compact:
            continue
        display_val = val if val is not None else "(unset)"
        if not q or q in v.lower() or q in display_val.lower():
            matched_key_vars.append((v, val))
    if matched_key_vars:
        add_section("Variables" if compact else "Active Variables")
        for k, val in matched_key_vars:
            if val is not None:
                items.append(
                    {
                        "kind": "key_var",
                        "text": f"  {k}={val}",
                        "copy": val,
                    }
                )
            else:
                items.append(
                    {
                        "kind": "tool_miss",
                        "text": f"  {k}=(unset)",
                        "copy": "",
                    }
                )

    # Optional expanded PATH view
    if expand_path and "PATH" in env:
        path_entries = [p for p in env["PATH"].split(":") if p]
        matched_paths = [
            (i + 1, p) for i, p in enumerate(path_entries) if not q or q in p.lower() or q == "path"
        ]
        if matched_paths:
            add_section(f"PATH ({len(path_entries)} entries)")
            for idx, p in matched_paths:
                exists = "" if os.path.isdir(p) else " [missing]"
                items.append(
                    {
                        "kind": "path_entry",
                        "text": f"  {idx:>2}. {p}{exists}",
                        "copy": p,
                    }
                )

    # Full Environment section (shown when show_all_env is on, or when user filters with /)
    if show_all_env or q:
        all_vars = []
        for k in sorted(env.keys()):
            val = env[k].replace("\n", "\\n")
            if not q or q in k.lower() or q in val.lower():
                all_vars.append((k, val))
        add_section(f"Environment ({len(all_vars)}/{len(env)})")
        for k, val in all_vars:
            items.append(
                {
                    "kind": "env",
                    "text": f"  {k}={val}",
                    "copy": val,
                }
            )

    return items


def run_plain(pane_info, source, env, tool_results, key_vars, compact=False, title=""):
    if title:
        print(f"=== {title} ===")
    print(f"Pane:   {pane_info['target']} ({pane_info['pane_id']})  cmd={pane_info['cmd']}")
    print(f"CWD:    {pane_info['cwd']}")
    print(f"Source: {source}")
    if tool_results:
        print("\n[Tools]")
        for t in tool_results:
            if t["path"]:
                ver = f" ({t['version']})" if t["version"] else ""
                print(f"  {t['tool']:<12} {t['path']}{ver}")
            else:
                print(f"  {t['tool']:<12} (not found)")
    if key_vars:
        print("\n[Variables]")
        any_kv = False
        for k in key_vars:
            if k in env:
                print(f"  {k}={env[k]}")
                any_kv = True
            elif compact:
                print(f"  {k}=(unset)")
                any_kv = True
        if not any_kv:
            print("  (none set)")


def resolve_lists(args):
    if args.tools is not None:
        tools_list = args.tools.split()
    else:
        tools_list = get_tmux_option("@pane-env-tools", DEFAULT_TOOLS).split()

    if args.vars is not None:
        vars_list = args.vars.split()
    else:
        vars_list = get_tmux_option("@pane-env-vars", DEFAULT_VARS).split()

    return tools_list, vars_list


def run_tui(stdscr, args):
    curses.curs_set(0)
    curses.use_default_colors()
    curses.mousemask(
        curses.BUTTON4_PRESSED | getattr(curses, "BUTTON5_PRESSED", 0x200000)
    )
    stdscr.keypad(True)

    curses.init_pair(1, curses.COLOR_BLUE, -1)       # section / header
    curses.init_pair(2, curses.COLOR_GREEN, -1)      # ok tool / active var
    curses.init_pair(3, curses.COLOR_CYAN, -1)       # cursor marker & active row (no bg fill)
    curses.init_pair(4, curses.COLOR_YELLOW, -1)     # search / notice
    curses.init_pair(5, curses.COLOR_WHITE, -1)      # dim

    c_header = curses.color_pair(1) | curses.A_BOLD
    c_ok = curses.color_pair(2) | curses.A_BOLD
    c_cursor = curses.color_pair(3) | curses.A_BOLD
    c_warn = curses.color_pair(4) | curses.A_BOLD
    c_dim = curses.color_pair(5) | curses.A_DIM

    def load_state():
        pinfo = get_target_pane_info(args.pane)
        env, src = resolve_pane_env(pinfo)
        tools_list, vars_list = resolve_lists(args)
        tresults = probe_tools(tools_list, env)
        return pinfo, env, src, tresults, vars_list

    pane_info, env, source, tool_results, key_vars = load_state()
    expand_path = False
    show_all_env = not args.compact
    query = ""
    search_mode = False
    selected = None  # Start in clean reading mode (no selection highlight until user moves)
    scroll_top = 0
    notice = ""

    def first_selectable(items_list):
        for i, it in enumerate(items_list):
            if it["kind"] != "section":
                return i
        return 0 if items_list else None

    while True:
        items = build_items(
            pane_info,
            source,
            env,
            tool_results,
            key_vars,
            expand_path,
            show_all_env,
            args.compact,
            query,
        )
        if not items:
            selected = None
            scroll_top = 0
        elif selected is not None:
            selected = max(0, min(selected, len(items) - 1))

        stdscr.erase()
        h, w = stdscr.getmaxyx()

        # Header: ultra-compact 1-line bar in compact mode; full 3-line header when expanded
        minimal_header = args.compact and not show_all_env
        if minimal_header:
            short_src = "snapshot" if "snapshot" in source else source
            safe_addstr(
                stdscr,
                0,
                1,
                f"{pane_info['target']} ({pane_info['pane_id']}) · {pane_info['cmd']} · {short_src}",
                c_dim,
            )
            safe_addstr(stdscr, 1, 0, "─" * w, c_dim)
            top_y = 2
        else:
            title_prefix = f"[{args.title}] " if args.title else ""
            safe_addstr(
                stdscr,
                0,
                1,
                f"{title_prefix}Pane: {pane_info['target']} ({pane_info['pane_id']})  cmd: {pane_info['cmd']}",
                c_header,
            )
            safe_addstr(stdscr, 1, 1, f"CWD:  {pane_info['cwd']}", 0)
            safe_addstr(stdscr, 2, 1, f"Env:  {source}", c_dim)
            safe_addstr(stdscr, 3, 0, "─" * w, c_dim)
            top_y = 4

        if search_mode or query:
            safe_addstr(stdscr, top_y, 1, f"/ {query}" + ("_" if search_mode else ""), c_warn)
            top_y += 1

        footer_rows = 2
        list_h = max(1, h - top_y - footer_rows)

        if selected is not None:
            if selected < scroll_top:
                scroll_top = selected
            elif selected >= scroll_top + list_h:
                scroll_top = selected - list_h + 1
        else:
            max_scroll = max(0, len(items) - list_h)
            scroll_top = max(0, min(scroll_top, max_scroll))

        for i in range(list_h):
            idx = scroll_top + i
            if idx >= len(items):
                break
            y = top_y + i
            item = items[idx]
            is_sel = selected is not None and idx == selected
            text = item["text"]

            if is_sel:
                safe_addstr(stdscr, y, 0, "▶", c_cursor)
                if item["kind"] == "section":
                    safe_addstr(stdscr, y, 2, text, c_cursor)
                else:
                    body = text[2:] if text.startswith("  ") else text
                    row_attr = c_cursor if item["kind"] in ("tool_ok", "key_var") else curses.A_BOLD
                    safe_addstr(stdscr, y, 2, body, row_attr)
            elif item["kind"] == "section":
                safe_addstr(stdscr, y, 1, f"▸ {text}", c_header)
            elif item["kind"] in ("tool_ok", "key_var"):
                safe_addstr(stdscr, y, 0, text, c_ok)
            elif item["kind"] == "tool_miss":
                safe_addstr(stdscr, y, 0, text, c_dim)
            else:
                safe_addstr(stdscr, y, 0, text, 0)

        # Footer
        safe_addstr(stdscr, h - 2, 0, "─" * w, c_dim)
        if notice:
            safe_addstr(stdscr, h - 1, 1, notice, c_warn)
        else:
            p_state = "on" if expand_path else "off"
            a_state = "on" if show_all_env else "off"
            safe_addstr(
                stdscr,
                h - 1,
                1,
                f"j/k:move /:find a:all({a_state}) p:PATH({p_state}) y:copy r:ref q:quit",
                c_dim,
            )

        stdscr.refresh()
        notice = ""

        try:
            ch = stdscr.get_wch()
        except curses.error:
            continue

        if ch == curses.KEY_RESIZE:
            continue

        if search_mode:
            if ch in ("\n", "\r", curses.KEY_ENTER):
                search_mode = False
            elif ch == "\x1b":
                query = ""
                search_mode = False
            elif ch in (curses.KEY_BACKSPACE, "\b", "\x7f"):
                query = query[:-1]
            elif ch == curses.KEY_UP:
                if items:
                    selected = len(items) - 1 if selected is None else max(0, selected - 1)
            elif ch == curses.KEY_DOWN:
                if items:
                    selected = first_selectable(items) if selected is None else min(len(items) - 1, selected + 1)
            elif isinstance(ch, str) and ch.isprintable():
                query += ch
            continue

        if ch == curses.KEY_MOUSE:
            try:
                _, _, _, _, bstate = curses.getmouse()
            except curses.error:
                continue
            if bstate & curses.BUTTON4_PRESSED:
                if selected is None:
                    scroll_top = max(0, scroll_top - 3)
                else:
                    selected = max(0, selected - 3)
            elif bstate & getattr(curses, "BUTTON5_PRESSED", 0x200000):
                if selected is None:
                    scroll_top = min(max(0, len(items) - list_h), scroll_top + 3)
                else:
                    selected = min(max(0, len(items) - 1), selected + 3)
            continue

        if ch in ("q", "\x1b"):
            if ch == "\x1b" and query:
                query = ""
                continue
            return
        elif ch in (curses.KEY_DOWN, "j"):
            if items:
                selected = first_selectable(items) if selected is None else min(len(items) - 1, selected + 1)
        elif ch in (curses.KEY_UP, "k"):
            if items:
                selected = len(items) - 1 if selected is None else max(0, selected - 1)
        elif ch == curses.KEY_NPAGE:
            if items:
                selected = first_selectable(items) if selected is None else min(len(items) - 1, selected + list_h)
        elif ch == curses.KEY_PPAGE:
            if items:
                selected = 0 if selected is None else max(0, selected - list_h)
        elif ch in ("g", curses.KEY_HOME):
            if items:
                selected = 0
        elif ch in ("G", curses.KEY_END):
            if items:
                selected = len(items) - 1
        elif ch == "/":
            search_mode = True
        elif ch == "a":
            show_all_env = not show_all_env
        elif ch == "p":
            expand_path = not expand_path
        elif ch == "r":
            pane_info, env, source, tool_results, key_vars = load_state()
            notice = "Refreshed!"
        elif ch == "y":
            if selected is None:
                notice = "Press j/k first to select a line to copy"
            elif items and items[selected].get("copy"):
                val = items[selected]["copy"]
                run_tmux("set-buffer", "--", val)
                notice = f"Copied to tmux buffer: {truncate_display(val, 40)}"
            else:
                notice = "Nothing to copy on this line"


def main():
    parser = argparse.ArgumentParser(description="Inspect a tmux pane's live environment.")
    parser.add_argument("--pane", help="Explicit tmux pane id (e.g. %%1)")
    parser.add_argument("--tools", default=None, help="Space-separated tool names to probe")
    parser.add_argument("--vars", default=None, help="Space-separated env var names to display")
    parser.add_argument("--title", default="", help="Optional header title")
    parser.add_argument("--compact", action="store_true", help="Show only selected tools/vars initially")
    parser.add_argument("--plain", action="store_true", help="Print plain text instead of TUI")
    args = parser.parse_args()

    if args.plain or not sys.stdout.isatty():
        pinfo = get_target_pane_info(args.pane)
        env, src = resolve_pane_env(pinfo)
        tools_list, vars_list = resolve_lists(args)
        tresults = probe_tools(tools_list, env)
        run_plain(pinfo, src, env, tresults, vars_list, compact=args.compact, title=args.title)
    else:
        os.environ.setdefault("ESCDELAY", "25")
        try:
            curses.wrapper(run_tui, args)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
