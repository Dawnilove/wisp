English | [한국어](README.ko.md) | [Website](https://dotorilab.github.io/clew/) | [Download clew.exe (v1.2.0)](https://github.com/DotoriLab/clew/releases/latest/download/clew.exe)

<p align="center">
  <img src="assets/clew-mascot.jpg" alt="clew (실타래)" width="148" />
</p>

<h1 align="center">clew (실타래) v1.2</h1>

<p align="center">
  An evolving harness that manages instruction files and hooks for Claude Code, Codex, and Antigravity from one place,<br/>
  and keeps only the rules a human approved in local git.
</p>

<p align="center">
  <a href="https://github.com/DotoriLab/clew/actions/workflows/ci.yml"><img src="https://github.com/DotoriLab/clew/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="https://github.com/DotoriLab/clew/actions/workflows/pages.yml"><img src="https://github.com/DotoriLab/clew/actions/workflows/pages.yml/badge.svg" alt="Pages" /></a>
  <a href="https://github.com/DotoriLab/clew/releases/latest"><img src="https://img.shields.io/github/v/release/DotoriLab/clew?color=e8b54a" alt="Release" /></a>
</p>

<p align="center">
  <a href="https://dotorilab.github.io/clew/"><b>Official Site (Cyanotype Atlas)</b></a> ·
  <a href="https://github.com/DotoriLab/clew/releases/latest/download/clew.exe"><b>Download clew.exe (Windows)</b></a> ·
  <a href="#quick-start"><b>Quick start</b></a>
</p>

| Supported OS | Supported agents | Runtime dependencies | License |
|:---:|:---:|:---:|:---:|
| Windows · macOS · Linux | Claude Code · Codex · Antigravity | 0 (Python 3.11+ stdlib · single Rust GUI binary) | [MIT](LICENSE) |

## 3D Yarn Orrery GUI (`clew.exe`)

`clew-ui` lays out scattered hooks, MCP servers, skills, and plugins across a 3D yarn planetary system. It ships as a single Rust + WebView2 + pure WebGL2 binary (~1.8 MB) and masks tokens and secrets as `***` before anything reaches the screen.

<p align="center">
  <img src="assets/clew-ui-hero.png" alt="clew-ui 3D yarn planetary system overview showing central golden yarn star orbited by Claude, Codex, Antigravity, Shared planets and outer nebulae" width="100%" />
</p>

| Planet 285% focus (click `Claude`) | Five-layer core panel (click the star) |
|:---:|:---:|
| <img src="assets/clew-ui-focus.png" alt="Claude planet 285% zoom view" width="100%" /> | <img src="assets/clew-ui-core.png" alt="L0 to L4 five-layer architecture panel" width="100%" /> |

- **Star**: the shared core (rules, security contract, sync engine). Click it to open the L0–L4 architecture panel.
- **Planets, moons, nebulae**: Claude, Codex, Antigravity, and Shared planets orbit with hook, MCP, skill, and plugin moons. External MCP servers and plugins live in outer nebulae.
- **Download**: grab [`clew.exe` from the latest release](https://github.com/DotoriLab/clew/releases/latest/download/clew.exe), or run `.\install.cmd --with-gui` on Windows to install the CLI and drop `clew.exe` onto your Desktop.

## Architecture at a glance

<p align="center">
  <img src="assets/clew-architecture.svg" alt="clew architecture connecting the shared core to 3 agents and feature modules" width="100%" />
</p>

### Five-layer module structure

| Tier | Scope | Details |
|:---:|---|---|
| **L0** | Core rules & security contract | Safety and collaboration rules plus the `***` secret-masking invariant |
| **L1** | CLI, sync & feature engine | Non-invasive sync for `CLAUDE.md` / `AGENTS.md` / `GEMINI.md` and 12 optional features |
| **L2** | Five hook & guard modules | Blocks risky commands, secret-file reads, and `sleep` polling loops |
| **L3** | Agent systems & skill packs | Per-agent 19+ skill packs, MCP servers, plugins, and Obsidian vault lookup |
| **L4** | Native GUI (`clew.exe`) | WebGL2 yarn orrery visualization and live list toggling |

### Core features

| Feature | Key command | Why it helps |
|---|---|---|
| 3D Orrery GUI | `.\install.cmd --with-gui` · `clew.exe` | Inspect and toggle hooks, MCP servers, skills, and plugins across all 3 agents |
| Rule evolution | `/evolve` → `clew approve` · `clew rollback` | Only rules your agent proposed and you approved land in local git. Undo any time |
| Non-invasive sync | `clew sync` | Writes only between `<!-- BEGIN CLEW -->` and `<!-- END CLEW -->`. Your own text stays untouched |
| Fast shell MCP (`clew-sh`) | `run` · `run_batch` · `session` | Runs `rg`, `fd`, `jq`, `outline`, and `fetch` in-process, avoiding Windows orphan-pipe hangs |
| Multi-agent role table | `clew init --main-agent <claude\|antigravity\|codex>` | Assigns 5 roles automatically around your main agent |
| Token visibility | `clew cost --detail` | Shows fixed per-turn token cost down to instruction files and skill descriptions |
| Token & verify gate hooks | `clew init --with token-gate-claude,verify-gate` | Blocks `sleep` polling loops up front and syntax-checks edited `.py` files (`py_compile`) |
| Skill packs & GitHub packs | `clew packs install <name\|owner/repo>` | Installs bundled packs and any GitHub skill pinned to a 40-character SHA |
| Second brain | `clew vault search <query>` | Read-only SQLite FTS5 search over your Obsidian vault (`harvest` ↔ `recall`) |
| MCP hub & project rules | `clew mcp print` · `clew project add` | Checks MCP configs for secrets before printing or delegating, and keeps project rules outside the team repo |

## Quick start

```sh
# uv (recommended, cross-platform)
uv tool install git+https://github.com/DotoriLab/clew
clew init

# or pipx
pipx install git+https://github.com/DotoriLab/clew
clew init
```

On Windows, clone and install both the CLI and Desktop `clew.exe`:

```cmd
git clone https://github.com/DotoriLab/clew clew
cd clew
.\install.cmd --with-gui
```

In a new terminal, check health and fixed per-turn token cost (default CLI output is in Korean; set `CLEW_LANG=en` for English):

```powershell
> clew doctor
> clew cost
> clew pending
```

Each problem or warning in `clew doctor` prints the command that fixes it.

## Features in detail

### 1. Non-invasive instruction file sync and rule evolution

<p align="center">
  <img src="assets/clew-workflow.svg" alt="clew evolution loop: local signals → /evolve proposal → human approval → local git commit → sync · rollback · cost" width="100%" />
</p>

1. Type `/evolve` in your agent. Proposals go into `~/.clew/pending/`.
2. List them with `clew pending` and preview one with `clew pending --show <ID>`.
3. Pick one:

| Command | What it does |
|---|---|
| `clew approve <ID>` | Apply and commit |
| `clew edit <ID>` | Edit the text, then approve |
| `clew reject <ID>` | Delete |
| `clew later <ID> --days 3` | Snooze the notice (1 to 30 days) |
| `clew rollback` | Undo the latest approval |

- `approve`, `edit`, `reject`, and `rollback` require human confirmation (`y` in a terminal, or the confirmation window). Piped input is refused.
- Approved rules are committed to your local git profile (`~/.clew/profile`).
- `clew sync` rewrites only the managed block in `CLAUDE.md`, `AGENTS.md`, and `GEMINI.md`.
- Also: `clew status` (one-line summary) and `clew report --weeks 4` (weekly approvals and tokens).

### 2. Main agent and multi-agent role table

```powershell
clew init --main-agent claude
clew init --main-agent antigravity --role "화면 검증=Codex"
```

- `--main-agent <claude|antigravity|codex>` implies `--orca` and previews a 5-role assignment table (`orca.roles`) centered on your main agent.
- Override specific roles with repeatable `--role "<role>=<value>"`. Role names are stored in Korean.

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
clew cost            # bytes and approximate tokens per agent
clew cost --detail   # per-item skill and agent descriptions
```

Toggle optional features with `--with` / `--without`, e.g. `clew init --with reply-guard,agents`:

| Name | What it does | Default |
|---|---|---|
| `codex-rules` | Adds 4 confirm-only rules to Codex ([limits, Korean](docs/core/Codex_규칙_한계.md)) | on |
| `reply-guard` | Makes Claude rewrite a mostly-English final reply in Korean | off |
| `compact-handoff` | After a Claude compact, feeds it `HANDOFF.compact.md` or `HANDOFF.md` | off |
| `token-gate-claude` / `codex` / `antigravity` | Blocks `sleep` polling loops and disallowed worker model calls (`antigravity` unverified) | off |
| `session-length-claude` / `codex` | Suggests `/compact` or a new session once transcript size exceeds 1.5 MB | off |
| `verify-gate` | On Claude `Stop`, syntax-checks edited `.py` files (`py_compile`, first 20) | off |
| `project-rules` | Injects the current project's `clew project` rules at Claude `SessionStart` | off |
| `clew-sh` | Registers the in-process POSIX shell MCP (`run` · `run_batch` · `session`) to avoid Windows orphan-pipe hangs | off |
| `agents` | Installs subagent definition files | off |

### 4. Skill packs and arbitrary GitHub packs

```powershell
clew packs
clew packs install <name>
clew packs install <owner/repo> [--path <subpath>]
clew packs remove <name>
```

| Group | Packs | What they do |
|---|---|---|
| Verify & STEM | `assay` · `stem` · `anvil` · `ship` · `wire` | Paper source & retraction checks (H1–H7), SI dimension/unit verification, failing-test-first TDD, pre-push gate, STM32 breadboard checks |
| Design & Visual | `blueprint` · `spec` · `clash` · `anatomy` · `folio` · `stageshow` | Architecture contracts, pre-code specs, 3-draft design competition, isometric SVG/WebGL/3D figures, academic PDF typesetting, product UI demos |
| Multi-agent Ops | `maestro` · `handoff` · `refresh` | Multi-agent lead coordination, evidence-backed `HANDOFF.md`, roadmap refresh and parallel resume |
| Vault & Prose | `recall` · `harvest` · `graphify` · `comb` · `tone` | 3-tier Obsidian vault lookup & harvest, knowledge graphs, instruction-file lint, Korean prose polish |
| External (pinned SHA) | `humanizer` · `improve` · `nothing-design` | De-AI English prose, codebase audit plans, Nothing-style UI |

- Arbitrary GitHub repos (`<owner/repo>`) resolve the 40-character commit SHA first and require human confirmation (`--yes` is not allowed).
- User-modified pack folders are moved intact to `~/.clew/backup/packs/` on reinstall or removal.

Optional plugins installed by hand (docs in Korean): [agent-guard](packs/agent-guard/README.md), [agent-band](packs/agent-band/README.md), [clew-band](packs/claude-plugins/clew-band/README.md).

### 5. Two-way second brain loop

| Direction | Tool | What it does |
|---|---|---|
| Write (session → vault) | `harvest` pack | Turns session findings into Obsidian notes |
| Read (vault → session) | `recall` pack | Read-only 3-layer vault wiki lookup |
| Full-text search | `clew vault search <query> [--limit N] [--no-sync]` | Incremental SQLite FTS5 `trigram` search over `wiki`, `project`, and `archive` |
| Reindex | `clew vault reindex` | Rebuilds the derived index without touching vault files |
| Semantic search | `tobi/qmd` MCP | Setup recipe in [MCP catalog guide (Korean)](docs/core/mcp_카탈로그_안내.md) |

### 6. MCP hub and per-project isolated rules

```powershell
clew mcp print .mcp.json --agent codex
clew mcp apply .mcp.json --agent claude --dry-run
clew mcp remove .mcp.json --agent claude
clew project add test-first "Read the related tests before editing"
clew project list
```

- `clew mcp print` / `apply` / `remove` block plaintext tokens, private keys, and secret assignments, and delegate changes to the official `claude` / `codex` CLI after human approval.
- `clew project` keeps per-project rules in a user-local folder (`projects/<proj-hash-12>/rules/`), leaving the team Git repo clean.

### 7. Cross-platform and English CLI

| Item | Details |
|---|---|
| OS | Windows (`install.cmd`) · macOS · Linux (`sh install.sh`), or `uv` / `pipx` |
| Signal location | Windows `%LOCALAPPDATA%\clew\signals`, macOS `~/Library/Application Support/clew/signals`, Linux `~/.local/share/clew/signals` |
| CLI language | Korean by default; set `CLEW_LANG=en` or `"language": "en"` in `profile.json` for English output |

## Install

### Requirements

- Windows, macOS, or Linux (primarily developed and tested on Windows 11)
- 64-bit Python 3.11 or newer
- git
- At least one of Claude Code, Codex, or Antigravity (`~/.claude`, `~/.codex`, `~/.gemini/config`)

### Option 1: One-line install (`uv` or `pipx`, recommended)

Use the commands in [Quick start](#quick-start). No cloned folder to keep around.

### Option 2: Clone and install

```sh
git clone https://github.com/DotoriLab/clew clew
cd clew

# Windows (CLI only)
.\install.cmd

# Windows (CLI + download clew.exe to Desktop)
.\install.cmd --with-gui

# macOS / Linux
sh install.sh
```

- Lists every planned file change and writes only after you answer `y`.
- Creates `~/.clew`, registers hooks and the `evolve` skill, and adds `~/.clew/bin` to your user PATH.
- Asks for signal collection consent at the end; without consent, nothing is collected.
- With the clone install, do not move or delete the cloned folder because hooks and `clew` execute from it.
- Refuses paths containing `` % $ " ` ! `` or curly double quotes.

### Installing through an agent

Run these commands in **PowerShell** (Git Bash rewrites `/c` and `.\install.cmd`):

1. Clone into a permanent folder (not a temp folder).
2. Run `cmd /c ".\install.cmd < NUL"` to print planned changes and exit with code 1 without modifying files.
3. Show the list to the user and get confirmation.
4. Run `.\install.cmd --yes` (with the same extra options such as `--with-gui`, `--orca`, `--with`).
5. Open a new terminal and run `clew doctor`.

## Hooks and collected data

Installation registers 2 hooks per agent (turn start and turn end). Signals are stored locally **only if you consent**, retained for 60 days, and never leave your machine. Conversation text, paths, and session IDs are never stored.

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
clew update       # clone install: previews incoming commits, fast-forwards and syncs on approval
clew uninstall
```

- For `uv` / `pipx` updates, run `uv tool upgrade clew` (or `pipx upgrade clew`), then `clew sync` (or `clew init`).
- For `uv` / `pipx` installs, run `clew uninstall` first to clean up agent hooks and managed blocks before running `uv tool uninstall clew` or `pipx uninstall clew`.
- Your profile (`~/.clew/profile`), collected data, and backups (`~/.clew/backup/`) remain; run `clew privacy wipe` first if you want collected data removed.

## Migrating from wisp

1. Run `wisp uninstall` before updating (or `git checkout 5727566^`, run `wisp uninstall`, then `git checkout main`).
2. Copy `~/.wisp` to `~/.clew` (excluding `bin\`, `runtime.json`, `wisp.lock`).
3. Copy `%LOCALAPPDATA%\wisp` to `%LOCALAPPDATA%\clew`.
4. Install `clew`, then run `clew init`, `clew doctor`, and `clew privacy resume`.

## Known limitations

- Cross-platform support for macOS and Linux is included, though primary live verification was done on Windows 11.
- The `clew.exe` GUI binary targets Windows WebView2 only.
- Codex hooks are unverified; Codex requires trusting hooks via `/hooks` before running them.
- Only Claude receives the turn-start proposal notice; other agents use `clew pending` or `clew status`.
- Proposals are generated only when you run `/evolve`.
- Optional hooks, agent definitions, optional plugins, and pack skills in Codex / Antigravity have not been verified in live agent sessions.
- In the optional plugins, `secret-guard` blocks `Grep` only when `path` points to a secret file.

## License

[MIT](LICENSE). Third-party code and text inside a pack follow the `LICENSE` / `NOTICE` in that pack's folder. External packs follow their own repository's license.
