English | [한국어](README.md)

# clew

<p align="center">
  <img src="assets/clew-mascot.jpg" alt="clew (실뭉치)" width="180" />
</p>

An **evolving harness** manager for Claude Code, Codex, and Antigravity from one place (Korean brand name: *실뭉치*).

- **Evolving harness (`/evolve` → human approval → `rollback`)**: Your agent proposes new rules via `/evolve`; only proposals you explicitly approve in a terminal (`y`) or confirmation window (`confirm_window`, piped input blocked) are committed to your local git profile (`~/.clew/profile`), and you can undo them anytime with `clew rollback`.
- **Non-invasive managed block (`<!-- BEGIN CLEW -->` ~ `<!-- END CLEW -->`)**: Syncs only the marked region inside each agent's global instruction file (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`) without touching any text outside it.
- **Per-turn fixed token cost (`clew cost`)**: Measures bytes and approximate tokens for each agent's managed block, full instruction file, and installed skill/agent `description` metadata (`--detail` for per-item breakdown) so prompt bloat stays visible.
- CLI output defaults to Korean; set `CLEW_LANG=en` or `"language": "en"` in `profile.json` to switch CLI output to English (bundled rules are in Korean).

## How it works

```mermaid
flowchart LR
    A["Local signal collection (with consent)"] --> B["/evolve rule proposal (pending/)"]
    B --> C["Human approval gate (terminal y / confirm window, pipe blocked)"]
    C --> D["~/.clew/profile/ local git commit"]
    D --> E["clew sync (non-invasive block sync)"]
    D --> F["clew rollback (undo latest approval)"]
    E --> G["clew cost (fixed per-turn token cost)"]
```

## Requirements

- Windows, macOS, or Linux (primarily developed and tested on Windows 11)
- 64-bit Python 3.11 or newer
- git
- At least one of Claude Code, Codex, Antigravity (detected by `~/.claude`, `~/.codex`, `~/.gemini/config`)

## Install

### Option 1: One-line install (`uv` or `pipx`, recommended — Windows, macOS, Linux)

No cloned repository folder to keep around (no restriction on moving or deleting a clone folder).

```sh
# uv
uv tool install git+https://github.com/DotoriLab/clew
clew init

# or pipx
pipx install git+https://github.com/DotoriLab/clew
clew init
```

### Option 2: Clone and install

```sh
git clone https://github.com/DotoriLab/clew clew
cd clew

# Windows
.\install.cmd

# macOS / Linux
sh install.sh
```

- It lists the files it will change and writes only after you answer `y`.
- It creates `~/.clew`, registers hooks and the `evolve` skill, and adds `~/.clew/bin` to your user PATH (if `uv`/`pipx` already placed `clew` on PATH, you may see a warning about another `clew` ahead of it).
- At the end it asks for consent to collect signals. Without consent nothing is collected.
- **With the clone install, do not move or delete the cloned folder.** The hooks and the `clew` command run the code in it.
- Installation is refused if the path contains `% $ " ` !` or curly double quotes.

Toggle optional features with `--with` / `--without`, e.g. `clew init --with reply-guard,agents` (or `.\install.cmd --with reply-guard,agents`)

| Name | What it does | Default |
|---|---|---|
| `codex-rules` | Adds 4 confirm-only rules to Codex ([limits, Korean](docs/core/Codex_규칙_한계.md)) | on |
| `reply-guard` | Makes Claude rewrite a mostly-English final reply in Korean | off |
| `compact-handoff` | After a Claude compact, feeds it `HANDOFF.compact.md` or `HANDOFF.md` | off |
| `token-gate-claude` | Token-gate hook that blocks `sleep` polling loops and disallowed worker model calls (Claude) | off |
| `token-gate-codex` | Token-gate hook that blocks `sleep` polling loops and disallowed worker model calls (Codex) | off |
| `token-gate-antigravity` | Token-gate hook that blocks `sleep` polling loops and disallowed worker model calls (Antigravity, **unverified**) | off |
| `session-length-claude` | Session-length notice hook that suggests `/compact` or a new session once transcript size exceeds 1.5 MB (Claude) | off |
| `session-length-codex` | Session-length notice hook that suggests `/compact` or a new session once transcript size exceeds 1.5 MB (Codex) | off |
| `verify-gate` | Optional hook that runs syntax checks on modified `.py` files on Claude `Stop` | off |
| `agents` | Installs subagent definition files | off |

For Orca, add `--orca` or `--orca-vault <path>`.

For multi-agent initial setup, pass `--main-agent`:

```powershell
clew init --main-agent claude
clew init --main-agent antigravity --role "화면 검증=Codex"
```

- `--main-agent <claude|antigravity|codex>` implies `--orca` and automatically generates and previews a 5-role assignment table (`orca.roles`) centered on your chosen main agent.
- In an interactive terminal you can fine-tune the table right after the preview, or override specific roles anytime with `--role "<role>=<value>"` (repeatable).

### Installing through an agent

Run the commands below in **PowerShell** (they do not work in Git Bash because Git Bash rewrites `/c` and `.\install.cmd`).

1. Clone into a folder you will not move or delete (do not use a temporary folder).
2. In PowerShell, run it once with no input: `cmd /c ".\install.cmd < NUL"`. It prints the planned changes, cancels (exit code 1), and changes nothing. If you do not see exit code 1 and the `취소했다` line, stop and tell the user.
3. Show that list to the user and get confirmation. Do not continue without it.
4. In PowerShell, install with `.\install.cmd --yes`. Pass the same extra options (`--orca`, `--with`, etc.) if used in step 2.
5. Open a new terminal and run `clew doctor` (in the same terminal, the updated user PATH is not loaded yet, so run `& "$env:USERPROFILE\.clew\bin\clew.cmd" doctor` in PowerShell or `"%USERPROFILE%\.clew\bin\clew.cmd" doctor` in cmd).

- Installing with `--yes` leaves signal collection off. To turn it on, the user runs `clew privacy consent` (in a non-interactive terminal this opens a 90-second `clew 수집 동의` confirmation window; to record refusal, run `clew privacy consent --no`).

## Check and sample output

In a new terminal, check health, per-turn token cost, and pending proposals (CLI output is in Korean):

```powershell
> clew doctor
경고: 동의 기록이 없어 수집하지 않는다
  고치는 명령: clew privacy consent
문제 없음
claude: 훅 설치됨 · 검증됨
codex: 훅 설치됨 · 미검증
  폴백: `clew pending`으로 대기 제안을 확인한다. Codex는 `/hooks`로 훅 신뢰를 승인해야 돈다.
antigravity: 훅 설치됨 · 검증됨
선택 파일 agents 꺼짐 · codex-rules 설치됨
claude: 알림 훅 알림 · 훅 알 수 없음 (수집 꺼짐)
codex: 알림 폴백 · 훅 미검증
antigravity: 알림 폴백 · 훅 알 수 없음 (수집 꺼짐)
대기 제안 1건

> clew cost
claude: 관리 구간 6607바이트 ≈ 2099토큰 · 파일 전체 6681바이트 ≈ 2118토큰
codex: 관리 구간 6849바이트 ≈ 2171토큰 · 파일 전체 6887바이트 ≈ 2180토큰
antigravity: 관리 구간 7100바이트 ≈ 2261토큰 · 파일 전체 7138바이트 ≈ 2271토큰
합계 (관리 구간): 약 6531토큰/턴 (근사: ASCII 4자 = 1토큰, 그 밖 1자 = 1토큰)

> clew pending
20261209T093000Z-0b7ab3  add_rule  all  2026-12-09T09:30:00Z  수정 전 관련 테스트 파일 먼저 확인
대기 1건
```

Each problem or warning in `clew doctor` comes with the command that fixes it.

## Use

1. Type `/evolve` in your agent. Proposals go into a queue.
2. List them with `clew pending`, preview one with `clew pending --show <ID>`.
3. Pick one:

| Command | What it does |
|---|---|
| `clew approve <ID>` | Apply and commit |
| `clew edit <ID>` | Edit the text, then approve |
| `clew reject <ID>` | Delete |
| `clew later <ID> --days 3` | Snooze the notice (1 to 30 days) |
| `clew rollback` | Undo the latest approval |

`approve`, `edit`, `reject` and `rollback` need a human confirmation (`y` in a terminal, or a confirmation window). Piped input is not accepted.

Also:
- `clew status`: one-line state
- `clew sync`: rewrite the managed blocks
- `clew cost` / `clew cost --detail`: measure managed block, full file, and installed skill/agent `description` bytes and approximate tokens (`--detail` lists individual items)
- `clew report --weeks 4`: weekly approvals and tokens
- `clew mcp print <catalog> [--agent claude|codex|antigravity]`: **print-only** MCP config snippets from a standard `.mcp.json` catalog (zero reads/writes to agent config files; blocks 3 plaintext secret classes: tokens, private keys, secret assignments). For an Obsidian vault semantic search recipe (`tobi/qmd`), see the [MCP catalog guide (Korean)](docs/core/mcp_카탈로그_안내.md).
- `clew mcp apply <catalog> [--agent claude|codex] [--dry-run]`: validates the `.mcp.json` catalog against the 3 secret classes and, after human confirmation in the confirmation window, delegates execution to the official CLI (`claude` / `codex`) without editing agent config files directly (on Windows, `.cmd` shims print manual commands for safety instead of auto-running).
- `clew vault search <query> [--limit N]` / `clew vault reindex`: incrementally indexes and searches your Obsidian vault (`orca.vault` — `wiki`, `project`, `archive`) via a read-only SQLite FTS5 trigram derived index (never writes to the vault).
- `clew project add/list/show/remove/path [--cwd <dir>]`: manages per-project modular rules in a user-local isolated folder (`projects/<proj-hash-12>/rules/`) without polluting the team Git repository (`add` and `remove` require preview and human confirmation).

## Packs

```powershell
clew packs                                       # list and install state
clew packs install <name>                        # install a pack from the manifest
clew packs install <owner/repo>                  # install a skill from any GitHub repo
clew packs install <owner/repo> --path <subpath> # install a skill from a repo subfolder
clew packs remove <name>
```

| Name | Source | What it does |
|---|---|---|
| `humanizer` | [blader/humanizer](https://github.com/blader/humanizer) (MIT) | De-AI English prose |
| `improve` | [shadcn/improve](https://github.com/shadcn/improve) (MIT) | Codebase audit and implementation plans |
| `nothing-design` | [dominikmartn/nothing-design-skill](https://github.com/dominikmartn/nothing-design-skill) (MIT) | Nothing-style UI |
| `stageshow` | [benjitaylor/skills](https://github.com/benjitaylor/skills) (MIT, except app icons and brand marks) | Faux product UI and cursor demos |
| `harvest` | this repo | Obsidian-style note pipeline |
| `design-clash` | this repo | Compare 3 design drafts |
| `prompt-check` | this repo | Review wording in instruction files |
| `refresh` | this repo | Update the roadmap and tidy sessions |
| `handoff` | this repo | Write `HANDOFF.md` |
| `ship` | this repo | Pre-commit / pre-push checklist |
| `data-iso` | this repo (partly from [anatomy](https://github.com/wheresryan22/anatomy), MIT) | Isometric SVG figures of measured data |
| `humanizer-ko` | this repo (adapted from `blader/humanizer`, `IsaacEryn/humanizer-ko`, `rkttu/humanizer-ko`, MIT) | De-AI Korean prose (32 patterns + SNS guide) |
| `spec` | this repo | Pre-code spec discipline (goal, non-goals, scope, failure bounds, verification command) |
| `tdd-debug` | this repo | Red-Green-Refactor TDD and root-cause debugging (with anti-rationalization table) |
| `recall` | this repo | Read-only 3-layer Obsidian vault wiki lookup for coding sessions |
| `collab-lead` | this repo | On-demand multi-agent lead coordination procedures (delegation, briefs, concurrency, stall handling) |
| `paper-report` | this repo | IEEE Transactions / Science two-column academic journal format for technical/research reports (PDF) |

The bundled manifest includes 17 packs (4 external + 13 local). External packs are downloaded at a pinned commit. When you pass an arbitrary GitHub repo outside the manifest (`<owner/repo>`, or `--path <subpath>` for a subfolder), clew first resolves the latest remote commit SHA, previews the source and SHA, and installs pinned to that SHA only after human confirmation (`--yes` is not allowed; requires terminal `y` or confirmation window). A folder with the same name that clew did not create is left alone. Unchanged reinstalls of the same version are skipped. On reinstall or removal (`clew packs remove <name>`), if a pack folder has files you added or edited (or anything that cannot be verified), clew moves the whole folder to `~/.clew/backup/packs/` and prints the path.

Optional plugins that `clew packs` does not install (install by hand, docs in Korean): [agent-guard](packs/agent-guard/README.md), [agent-band](packs/agent-band/README.md), [clew-band](packs/claude-plugins/clew-band/README.md).

## Hooks and collected data

Installation registers 2 hooks per agent (turn start and turn end). When proposals are waiting, Claude shows a one-line notice at turn start. The optional hooks (`reply-guard`, `compact-handoff`, `verify-gate`, `token-gate-*`) store nothing; `session-length-*` writes only a zone number to the temp folder to avoid duplicate notices (it never reads conversation text).

Signals are stored **only if you consent**.

- Stored: format version, time, agent, kind, an 8-character salted hash of the project folder; depending on the agent, `permission_mode`, `terminationReason`, `executionNum`, error category name
- Not stored: conversation text, paths, session IDs
- Location: `%LOCALAPPDATA%\clew\signals` on Windows, `~/Library/Application Support/clew/signals` on macOS, `~/.local/share/clew/signals` on Linux (never sent off your machine)
- Retention: 60 days; old signals are deleted when you run `clew pending`, `clew evolve`, `clew later`, or confirm `approve` / `reject` / `edit`

| To | Run |
|---|---|
| Pause / resume collection | `clew privacy pause` / `clew privacy resume` |
| Consent / refuse | `clew privacy consent` / `clew privacy consent --no` |
| See what is stored | `clew privacy show` |
| Delete collected data | `clew privacy wipe` |
| Turn optional hooks off | `clew init --without reply-guard,compact-handoff` |
| Remove all hooks | `clew uninstall` |

## Update and uninstall

```powershell
clew update       # clone install: shows incoming commits; on approval, fast-forwards and syncs
# uv / pipx install: uv tool upgrade clew or pipx upgrade clew
clew uninstall
```

- If `clew update` says skills changed, run `clew init` again.
- Updating a `uv` / `pipx` install: run `uv tool upgrade clew` (or `pipx upgrade clew`), then `clew sync` (or `clew init`).
- Uninstalling a `uv` / `pipx` install: always run `clew uninstall` first to clean up agent hooks and managed blocks, then run `uv tool uninstall clew` (or `pipx uninstall clew`).
- Update a pack with `clew packs install <name>` (if you added or edited files, the old folder is moved whole to `~/.clew/backup/packs/`). If the skills folder is a junction to another drive and the move fails, the folder goes to `clew-pack-backup/` next to the real skills folder on that drive, and clew prints the path.
- If you edited the `evolve` skill, the Codex rules or an agent definition file, `clew init` and `clew uninstall` save a copy in `~/.clew/backup/files/` before they overwrite or delete it, and print the path.
- `clew uninstall` removes the hooks, the `evolve` skill, the managed blocks, installed packs, the `clew` command, the PATH entry and the `.clew-bak` backups. If a step fails, the `clew` command and the PATH entry stay. Fix the cause and run `clew uninstall` again.
- Your profile (`~/.clew/profile`), collected data, and backups (`~/.clew/backup/`, `clew-pack-backup/`) stay. To delete collected data, run `clew privacy wipe` **first**.

## Migrating from wisp

1. **First**, remove the old installation **before updating the code**.
   - A. If you can still run the old version, run `wisp uninstall`.
   - B. If the code has already been updated to `clew`, run `git checkout 5727566^`, run `wisp uninstall`, and then return with `git checkout main`. Otherwise, remove these items manually: `wisp-hook.py` hook entries in your agent config files, `<!-- BEGIN WISP -->` to `<!-- END WISP -->` in `CLAUDE.md` / `AGENTS.md` / `GEMINI.md`, `~/.codex/rules/wisp.rules`, any `evolve` skill folder containing `<!-- wisp-skill -->`, and any agent definition file marked with `wisp-agent`.
2. Copy `~/.wisp` to `~/.clew`. Do not copy `bin\`, `runtime.json`, or `wisp.lock` (`profile\` with approved rules and `pending\` with queued proposals are what matter).
3. Copy `%LOCALAPPDATA%\wisp` to `%LOCALAPPDATA%\clew` (collection consent and signals).
4. If installed via `uv` or `pipx`, run `uv tool uninstall wisp` or `pipx uninstall wisp`.
5. Install `clew`, then run `clew init` and `clew doctor`.
6. Run `clew privacy resume` (the old `wisp uninstall` leaves collection paused, and step 3 copies `state.json` along with that paused state).

- If an old installation remains, `clew init` stops without writing anything and `clew doctor` reports it as a problem.
- Earlier approvals can still be undone with `clew rollback`.
- Remove any manually installed `wisp-band` plugin and install `clew-band` instead (the plugin name changed).

## Known limitations

- Cross-platform support for macOS and Linux (`install.sh`, `uv`/`pipx`, and path handling) is included, though primary live verification was performed on Windows 11.
- Codex hooks are unverified. Codex does not run a hook until you trust it.
- Only Claude gets the hook notice. For other agents use `clew pending` or `clew status`.
- Proposals exist only after you run `/evolve`.
- The optional hooks, agent definitions and the 3 optional plugins have not been verified in live agent sessions.
- Pack skills have not been verified in Codex or Antigravity.
- Without the `py` launcher, clew refuses to create `clew.cmd` if the Python path is still non-ASCII after replacing `%LOCALAPPDATA%` / `%USERPROFILE%`.
- While expired signals are being pruned, a single concurrent new signal may be dropped.
- Pack downloads have no transfer or temporary disk cap (the 5 MB / 500-file check runs after download).
- In the optional plugins, `secret-guard` blocks `Grep` only when `path` points to a secret file, not folder-wide searches or searches selecting a secret file with `glob`.

## License

[MIT](LICENSE). Third-party code and text inside a pack follow the `LICENSE` / `NOTICE` in that pack's folder. External packs follow their own repository's license.
