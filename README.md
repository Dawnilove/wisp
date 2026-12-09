English | [한국어](README.ko.md)

<p align="center">
  <img src="assets/clew-mascot.jpg" alt="clew (실뭉치)" width="180" />
</p>

<h1 align="center">clew (실타레)</h1>

<p align="center"><b>An evolving harness that manages instruction files and hooks for Claude Code, Codex, and Antigravity from one place, and keeps only the rules a human approved.</b></p>

| Supported OS | Supported agents | Runtime dependencies | License |
|:---:|:---:|:---:|:---:|
| Windows · macOS · Linux | Claude Code · Codex · Antigravity | 0 (Python 3.11+ standard library) | [MIT](LICENSE) |

## Architecture at a glance

<p align="center">
  <img src="assets/clew-architecture.svg" alt="clew architecture: the clew core (local git profile, non-invasive block, token meter) connects 3 agents and 6 feature modules" width="100%" />
</p>

### 8 core features

| Feature | Key command | Why it helps |
|---|---|---|
| Rule evolution | `/evolve` → `clew approve` · `clew rollback` | Only rules your agent proposed and you approved land in local git. Undo any time |
| Non-invasive sync | `clew sync` | Writes only between `<!-- BEGIN CLEW -->` and `<!-- END CLEW -->`. Your own text stays as it is |
| Multi-agent role table | `clew init --main-agent <claude\|antigravity\|codex>` | Assigns 5 roles automatically around your main agent |
| Token visibility | `clew cost --detail` | Shows the fixed per-turn token cost, down to instruction files and skill descriptions |
| Token and verify gate hooks | `clew init --with token-gate-claude,verify-gate` | Blocks `sleep` polling loops up front and pre-checks the syntax of edited `.py` files (`py_compile`) |
| 17 skill packs | `clew packs install <name\|owner/repo>` | Installs curated packs and any GitHub skill pinned to a 40-character SHA |
| Second brain | `clew vault search <query>` | Full-text, read-only search of your Obsidian vault (`harvest` ↔ `recall`) |
| MCP hub and project rules | `clew mcp print` · `clew project add` | Checks MCP configs for secrets before printing or delegating, and keeps project rules outside the team repo |

## Features in detail

### 1. Non-invasive instruction file sync and rule evolution

<p align="center">
  <img src="assets/clew-workflow.svg" alt="clew evolution loop: local signals → /evolve proposal → human approval → local git commit → sync · rollback · cost" width="100%" />
</p>

1. Type `/evolve` in your agent. Proposals go into a queue (`~/.clew/pending/`).
2. List them with `clew pending`. Preview one with `clew pending --show <ID>`.
3. Pick one:

| Command | What it does |
|---|---|
| `clew approve <ID>` | Apply and commit |
| `clew edit <ID>` | Edit the text, then approve |
| `clew reject <ID>` | Delete |
| `clew later <ID> --days 3` | Snooze the notice (1 to 30 days) |
| `clew rollback` | Undo the latest approval |

- `approve`, `edit`, `reject` and `rollback` need a human confirmation (`y` in a terminal, or the `confirm_window` confirmation window). Piped input is not accepted.
- Approved rules are committed to your local git profile (`~/.clew/profile`).
- `clew sync` rewrites only the managed block in each agent's global instruction file (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`).
- Also: `clew status` (one-line state), `clew report --weeks 4` (weekly approvals and tokens).

### 2. Main agent and multi-agent role table

```powershell
clew init --main-agent claude
clew init --main-agent antigravity --role "화면 검증=Codex"
```

- `--main-agent <claude|antigravity|codex>` implies `--orca`. It builds and previews a 5-role assignment table (`orca.roles`) centered on your main agent.
- In an interactive terminal, adjust roles right after the preview. Override specific roles with `--role "<role>=<value>"` (repeatable). Role names are stored in Korean.

Table for `--main-agent claude` with all 3 agents installed:

| Role (stored name) | Assigned to |
|---|---|
| Lead (`총괄`) | Claude |
| Design and research (`설계 · 조사`) | Claude → Antigravity |
| Implementation (`구현`) | Claude → Codex |
| Review and integration check (`리뷰 · 통합 검증`) | Antigravity or Codex (not the implementer) |
| Screen check (`화면 검증`) | Antigravity |

### 3. Token visibility and control gates

```powershell
clew cost            # bytes and approximate tokens per agent: managed block and full file
clew cost --detail   # adds per-item installed skill and agent descriptions
```

- `clew cost` also totals, as a separate line, the approved rules that the `project-rules` hook injects in the current folder.
- Token counts are approximate (4 ASCII chars = 1 token, any other char = 1 token). Korean text may read about 20% lower than a real BPE tokenizer (measured against `tiktoken cl100k_base`).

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
| `verify-gate` | On Claude `Stop`, pre-checks the syntax of edited `.py` files (`py_compile`, first 20, one warning line beyond that). It does not run tests | off |
| `project-rules` | At Claude session start (`SessionStart`), injects the current project's `clew project` rules | off |
| `agents` | Installs subagent definition files | off |

### 4. 17 skill packs and any GitHub pack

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
| `paper-report` | this repo | Science / IEEE monochrome academic PDF reports (1-column abstract → 2-column body, booktabs, vector figures) |

- The bundled manifest includes 17 packs (4 external + 13 local). External packs are downloaded at a pinned commit.
- For an arbitrary GitHub repo outside the manifest (`<owner/repo>`, or `--path <subpath>` for a subfolder), clew first resolves the 40-character SHA of the latest remote commit and previews the source and SHA. It installs pinned to that SHA only after human confirmation (`--yes` is not allowed; requires terminal `y` or the confirmation window).
- A folder with the same name that clew did not create is left alone. Unchanged reinstalls of the same version are skipped.
- On reinstall or removal, if a pack folder has files you added or edited (or anything that cannot be verified), clew moves the whole folder to `~/.clew/backup/packs/` and prints the path.

Optional plugins that `clew packs` does not install (install by hand, docs in Korean): [agent-guard](packs/agent-guard/README.md), [agent-band](packs/agent-band/README.md), [clew-band](packs/claude-plugins/clew-band/README.md).

### 5. Two-way second brain loop

| Direction | Tool | What it does |
|---|---|---|
| Write (session → vault) | `harvest` pack | Turns knowledge from a session into Obsidian-style notes |
| Read (vault → session) | `recall` pack | Read-only 3-layer lookup of the vault wiki |
| Full-text search | `clew vault search <query> [--limit N] [--no-sync]` | Incrementally searches `wiki`, `project`, `archive` notes via a SQLite FTS5 `trigram` derived index. Skips the vault scan within 30 seconds of the last sync. `--no-sync` uses the existing index only |
| Reindex | `clew vault reindex` | Forces an index rebuild (never writes to the vault) |
| Semantic search | `tobi/qmd` MCP | Connect it with the recipe in the [MCP catalog guide (Korean)](docs/core/mcp_카탈로그_안내.md) |

Set the vault path with `clew init --orca-vault <path>` (`orca.vault`).

### 6. MCP hub and per-project isolated rules

```powershell
clew mcp print .mcp.json --agent codex        # print per-agent config snippets only
clew mcp apply .mcp.json --agent claude --dry-run
clew mcp remove .mcp.json --agent claude      # unregister via the official CLI after human approval
clew project add test-first "Read the related tests before editing"   # saved after preview and approval
clew project list
```

- `clew mcp print <catalog> [--agent claude|codex|antigravity]`: **print-only** MCP config snippets from a standard `.mcp.json` catalog. It never reads or writes agent config files. It blocks 3 plaintext secret classes: tokens, private keys, secret assignments.
- `clew mcp apply <catalog> [--agent claude|codex] [--dry-run]`: checks the 3 secret classes, then delegates to the official CLI (`claude` / `codex`) after human approval in the confirmation window. It never edits agent config files directly. On Windows, `.cmd` shims print manual commands for safety instead of auto-running.
- `clew mcp remove <catalog>`: unregisters servers added by `apply` the same way (human approval + delegation to the official CLI). It never edits agent config files directly.
- `clew project add/list/show/remove/path [--cwd <dir>]`: keeps per-project modular rules in a user-local isolated folder (`projects/<proj-hash-12>/rules/`). No files appear in the team Git repository. `add` and `remove` require preview and human confirmation.
- Turn on the `project-rules` optional hook to inject these rules at Claude session start. Before injecting, it re-checks the sha256 hash recorded at approval, the size cap and the secret scan, and skips any file that fails. The injected tokens are added to `clew cost`.
- Existing project rules created before this update will not be injected until you check them with `clew project list` and re-approve with `clew project add`.

### 7. Cross-platform and English CLI

| Item | Details |
|---|---|
| OS | Windows (`install.cmd`) · macOS · Linux (`sh install.sh`), or `uv` / `pipx` |
| Signal location | Windows `%LOCALAPPDATA%\clew\signals`, macOS `~/Library/Application Support/clew/signals`, Linux `~/.local/share/clew/signals` |
| CLI output language | Korean by default. Set `CLEW_LANG=en` or `"language": "en"` in `profile.json` for English output (bundled rules are in Korean) |

## Quick start

```sh
# uv (recommended)
uv tool install git+https://github.com/DotoriLab/clew
clew init

# or pipx
pipx install git+https://github.com/DotoriLab/clew
clew init
```

For a clone install, see [Install](#install) (Windows `.\install.cmd`, macOS / Linux `sh install.sh`).

In a new terminal, check health, per-turn token cost, and pending proposals (default CLI output is in Korean):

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
합계 (관리 구간): 약 6531토큰/턴 (근사: ASCII 4자 = 1토큰, 그 밖 1자 = 1토큰. 한국어는 실제 BPE 토크나이저보다 약 20% 낮게 나올 수 있다 · tiktoken cl100k_base 기준)

> clew pending
20261209T093000Z-0b7ab3  add_rule  all  2026-12-09T09:30:00Z  수정 전 관련 테스트 파일 먼저 확인
대기 1건
```

Each problem or warning in `clew doctor` comes with the command that fixes it.

## Install

### Requirements

- Windows, macOS, or Linux (primarily developed and tested on Windows 11)
- 64-bit Python 3.11 or newer
- git
- At least one of Claude Code, Codex, Antigravity (detected by `~/.claude`, `~/.codex`, `~/.gemini/config`)

### Option 1: One-line install (`uv` or `pipx`, recommended)

Use the commands in [Quick start](#quick-start). No cloned repository folder to keep around (no restriction on moving or deleting a clone folder).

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
- For Orca, add `--orca` or `--orca-vault <path>`. For optional features, see the table in [Token visibility and control gates](#3-token-visibility-and-control-gates).

### Installing through an agent

Run the commands below in **PowerShell** (they do not work in Git Bash because Git Bash rewrites `/c` and `.\install.cmd`).

1. Clone into a folder you will not move or delete (do not use a temporary folder).
2. In PowerShell, run it once with no input: `cmd /c ".\install.cmd < NUL"`. It prints the planned changes, cancels (exit code 1), and changes nothing. If you do not see exit code 1 and the `취소했다` line, stop and tell the user.
3. Show that list to the user and get confirmation. Do not continue without it.
4. In PowerShell, install with `.\install.cmd --yes`. Pass the same extra options (`--orca`, `--with`, etc.) if used in step 2.
5. Open a new terminal and run `clew doctor` (in the same terminal, the updated user PATH is not loaded yet, so run `& "$env:USERPROFILE\.clew\bin\clew.cmd" doctor` in PowerShell or `"%USERPROFILE%\.clew\bin\clew.cmd" doctor` in cmd).

- Installing with `--yes` leaves signal collection off. To turn it on, the user runs `clew privacy consent` (in a non-interactive terminal this opens a 90-second `clew 수집 동의` confirmation window; to record refusal, run `clew privacy consent --no`).

## Hooks and collected data

Installation registers 2 hooks per agent (turn start and turn end). When proposals are waiting, Claude shows a one-line notice at turn start. The optional hooks (`reply-guard`, `compact-handoff`, `verify-gate`, `project-rules`, `token-gate-*`) store nothing; `session-length-*` writes only a zone number to the temp folder to avoid duplicate notices (it never reads conversation text).

Signals are stored **only if you consent**.

- Stored: format version, time, agent, kind, an 8-character salted hash of the project folder; depending on the agent, `permission_mode`, `terminationReason`, `executionNum`, error category name
- Not stored: conversation text, paths, session IDs
- Location: see the table in [Cross-platform and English CLI](#7-cross-platform-and-english-cli) (never sent off your machine)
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
