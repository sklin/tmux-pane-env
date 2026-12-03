# tmux-pane-env

輕量、零外部套件、跨 shell（**bash / zsh / csh / tcsh**）的 tmux 外掛：按下快捷鍵即在獨立彈窗內顯示**目前 pane 的真實環境變數、工具路徑與版本**（例如多版本 Python / `venv` / `conda` / `nvm`），完全不汙染原 pane 的終端機輸出。

## 特色

- **不汙染 pane 輸出**：`tmux >= 3.2` 使用 `display-popup` 彈窗（舊版自動 fallback 為臨時 split pane）。
- **精準反映每個 pane 各自環境**：支援 `bash`、`zsh`、`csh`、`tcsh` 的 per-pane atomic 快照（寫在 `$XDG_RUNTIME_DIR` tmpfs，權限 `0700`），搭配 Linux `/proc/<tpgid>/environ` 混合讀取（連無 hook 的前景子行程也能抓到）。
- **零相依**：純 POSIX `sh` ＋ Python 3 標準函式庫（免 `fzf`、免 `pip`）。
- **互動檢視器**：支援 `/` 即時搜尋過濾、`p` 逐行展開 `PATH`、`y` 複製到 tmux buffer、`r` 即時重整。
- **易安裝／零殘留移除**：提供一鍵 `install.sh` / `uninstall.sh`，保留 symlink 結構，移除不留任何檔案。

---

## 安裝方式

### 方式 A：一鍵安裝（推薦，適用任何工作機）

將整個 `tmux-pane-env/` 資料夾複製到目標機器後執行：

```sh
./install.sh
```

預設安裝到 `~/.tmux/plugins/tmux-pane-env`（可用 `--dir <路徑>` 自訂），並自動在偵測到的 `~/.tmux.conf`、`~/.bashrc`、`~/.zshrc`、`~/.tcshrc`、`~/.cshrc` 補上單行防護區塊。

完成後重載設定：

```sh
tmux source-file ~/.tmux.conf
# 並重開 shell 或新開一個 tmux pane
```

### 方式 B：搭配 TPM 或手動安裝

1. 在 `~/.tmux.conf` 加入：
   ```tmux
   # 使用 TPM（加入後按 Prefix + I 安裝）：
   set -g @plugin 'sklin/tmux-pane-env'

   # 或免 TPM 直接手動載入：
   # run-shell "~/.tmux/plugins/tmux-pane-env/pane-env.tmux"
   ```
2. 依你使用的 shell 加入對應的一行：
   - **bash（`~/.bashrc`）或 zsh（`~/.zshrc`）**：
     ```sh
     [ -r "$HOME/.tmux/plugins/tmux-pane-env/hooks/shell-hook.sh" ] && . "$HOME/.tmux/plugins/tmux-pane-env/hooks/shell-hook.sh"
     ```
   - **csh / tcsh（`~/.cshrc` 或 `~/.tcshrc`）**：
     ```csh
     if ( -r "$HOME/.tmux/plugins/tmux-pane-env/hooks/shell-hook.csh" ) source "$HOME/.tmux/plugins/tmux-pane-env/hooks/shell-hook.csh"
     ```

---

## 設定選項（全部寫在 `~/.tmux.conf`）

放在 `run-shell`（或 `tpm` 初始化）**之前**即可自訂：

### 單組設定（預設）

```tmux
# 觸發快捷鍵（預設 Prefix + i）
set -g @pane-env-key 'i'

# 頂部要檢查 which 與版本的工具清單（以空白分隔）
# 支援語法：
#   python3       -> which + --version（go/java/tmux 內建正確參數）
#   mytool:       -> 只做 which，完全不執行程式（適合未知或內部工具）
#   mytool:-v     -> which + 自訂版本參數（如 -v / -V / version）
set -g @pane-env-tools 'python3 python pip node rustc gcc'

# 置頂高亮顯示的重點環境變數（僅顯示目前有設定的項目）
set -g @pane-env-vars 'VIRTUAL_ENV CONDA_DEFAULT_ENV PYENV_VERSION PYTHONPATH CUDA_VISIBLE_DEVICES HTTP_PROXY HTTPS_PROXY'

# 預設是否將全部 Environment 折起來（on = 只顯示上方指定工具與變數，按 a 或 / 再展開）
set -g @pane-env-compact 'on'

# 彈窗大小
set -g @pane-env-width '80%'
set -g @pane-env-height '80%'
```

### 多組設定（Profiles，不同快捷鍵看不同環境／工具）

```tmux
# 列出要啟用的 profile 名稱（以空白分隔）
set -g @pane-env-profiles 'vars py'

# 第 1 組：Prefix + e -> 只顯示 env1, env2, env3（未設定的也會明確標示 (unset)）
set -g @pane-env-profile-vars-key     'e'
set -g @pane-env-profile-vars-title   'Project Vars'
set -g @pane-env-profile-vars-vars    'ENV1 ENV2 ENV3'
set -g @pane-env-profile-vars-compact 'on'    # 預設 on：只顯示指定項目（彈窗內按 a 可展開全部 env）

# 第 2 組：Prefix + p -> 顯示 which program4（與版本）以及 ENV5
set -g @pane-env-profile-py-key     'p'
set -g @pane-env-profile-py-title   'Python & Env5'
set -g @pane-env-profile-py-tools   'python3 python'
set -g @pane-env-profile-py-vars    'VIRTUAL_ENV ENV5'
set -g @pane-env-profile-py-width   '70%'     # 選填：覆寫該組彈窗寬度
set -g @pane-env-profile-py-height  '50%'     # 選填：覆寫該組彈窗高度

# 若同時還想保留一組「完整全部環境」的快捷鍵，額外指定 @pane-env-key 即可：
set -g @pane-env-key 'i'
```

---

## 使用方式

在任一 pane 按下你設定的快捷鍵（預設 **`<Prefix> + i`**）開啟環境資訊卡：

| 按鍵 | 功能 |
|---|---|
| `↑ / ↓` 或 `j / k` / 滾輪 | 上下捲動 |
| `PgUp / PgDn` / `g / G` | 翻頁 / 跳至頂部或底部 |
| `/` | 即時過濾搜尋（工具名稱、路徑、環境變數名與值） |
| `a` | 開關顯示「全部環境變數」（精簡 Profile 模式下可隨時展開） |
| `p` | 開關逐行展開 `PATH`（含序號與目錄是否存在檢查） |
| `y` | 複製目前選取項目的路徑或值到 tmux paste buffer |
| `r` | 重新整理環境資料 |
| `q` 或 `Esc` | 關閉彈窗（搜尋中按 `Esc` 先清空關鍵字） |

---

## 移除方式

```sh
~/.tmux/plugins/tmux-pane-env/uninstall.sh
```

會自動清除 `~/.tmux.conf` 及各 shell rc 檔中的標記區塊、暫存快照目錄與外掛資料夾（加上 `--keep-files` 可僅移除設定而保留原始碼目錄）。
