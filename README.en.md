English | [한국어](README.md)

# wisp

Manage the settings (harness) of Claude Code, Codex and Antigravity in one place.

- wisp writes a **WISP managed block** into each agent's global instruction file (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`). It does not change text outside the block.
- `/evolve` proposes new rules. Only the ones you approve are applied, and you can roll them back.
- Your profile (`~/.wisp/profile`) is a local git repository.
- Command output and the bundled rules are in Korean.

## Requirements

- Windows (developed and tested on Windows 11)
- 64-bit Python 3.11 or newer
- git
- At least one of Claude Code, Codex, Antigravity (detected by `~/.claude`, `~/.codex`, `~/.gemini/config`)

## Install

```powershell
git clone https://github.com/DotoriLab/wisp wisp
cd wisp
.\install.cmd
```

- It lists the files it will change and writes only after you answer `y`.
- It creates `~/.wisp`, registers hooks and the `evolve` skill, and adds the `wisp` command to your user PATH.
- At the end it asks for consent to collect signals. Without consent nothing is collected.
- **Do not move or delete the cloned folder.** The hooks and the `wisp` command run the code in it.
- Installation is refused if the path contains `% $ " ` !` or curly double quotes.

Toggle optional features with `--with` / `--without`, e.g. `.\install.cmd --with reply-guard,agents`

| Name | What it does | Default |
|---|---|---|
| `codex-rules` | Adds 4 confirm-only rules to Codex ([limits, Korean](docs/core/Codex_규칙_한계.md)) | on |
| `reply-guard` | Makes Claude rewrite a mostly-English final reply in Korean | off |
| `compact-handoff` | After a Claude compact, feeds it `HANDOFF.compact.md` or `HANDOFF.md` | off |
| `agents` | Installs subagent definition files | off |

For Orca, add `--orca` or `--orca-vault <path>`.

### Installing through an agent

Run the commands below in **PowerShell** (they do not work in Git Bash because Git Bash rewrites `/c` and `.\install.cmd`).

1. Clone into a folder you will not move or delete (do not use a temporary folder).
2. In PowerShell, run it once with no input: `cmd /c ".\install.cmd < NUL"`. It prints the planned changes, cancels (exit code 1), and changes nothing. If you do not see exit code 1 and the `취소했다` line, stop and tell the user.
3. Show that list to the user and get confirmation. Do not continue without it.
4. In PowerShell, install with `.\install.cmd --yes`. Pass the same extra options (`--orca`, `--with`, etc.) if used in step 2.
5. Open a new terminal and run `wisp doctor` (in the same terminal, the updated user PATH is not loaded yet, so run `& "$env:USERPROFILE\.wisp\bin\wisp.cmd" doctor` in PowerShell or `"%USERPROFILE%\.wisp\bin\wisp.cmd" doctor` in cmd).

- Installing with `--yes` leaves signal collection off. To turn it on, the user runs `wisp privacy consent` (in a non-interactive terminal this opens a 90-second `wisp 수집 동의` confirmation window; to record refusal, run `wisp privacy consent --no`).

## Check

In a new terminal:

```powershell
wisp doctor
```

Each problem comes with the command that fixes it.

## Use

1. Type `/evolve` in your agent. Proposals go into a queue.
2. List them with `wisp pending`, preview one with `wisp pending --show <ID>`.
3. Pick one:

| Command | What it does |
|---|---|
| `wisp approve <ID>` | Apply and commit |
| `wisp edit <ID>` | Edit the text, then approve |
| `wisp reject <ID>` | Delete |
| `wisp later <ID> --days 3` | Snooze the notice (1 to 30 days) |
| `wisp rollback` | Undo the latest approval |

`approve`, `edit`, `reject` and `rollback` need a human confirmation (`y` in a terminal, or a confirmation window). Piped input is not accepted.

Also: `wisp status` (one-line state), `wisp sync` (rewrite the managed blocks), `wisp cost` (fixed per-turn cost), `wisp report --weeks 4` (weekly approvals and tokens).

## Packs

```powershell
wisp packs                  # list and install state
wisp packs install <name>
wisp packs remove <name>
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

External packs are downloaded at a pinned commit. A folder with the same name that wisp did not create is left alone. Unchanged reinstalls of the same version are skipped. If a pack folder has files you added or edited (or anything that cannot be verified), wisp moves the whole folder to `~/.wisp/backup/packs/` and prints the path.

Optional plugins that `wisp packs` does not install (install by hand, docs in Korean): [agent-guard](packs/agent-guard/README.md), [agent-band](packs/agent-band/README.md), [wisp-band](packs/claude-plugins/wisp-band/README.md).

## Hooks and collected data

Installation registers 2 hooks per agent (turn start and turn end). When proposals are waiting, Claude shows a one-line notice at turn start. The optional hooks (`reply-guard`, `compact-handoff`) store nothing.

Signals are stored **only if you consent**.

- Stored: format version, time, agent, kind, an 8-character salted hash of the project folder; depending on the agent, `permission_mode`, `terminationReason`, `executionNum`, error category name
- Not stored: conversation text, paths, session IDs
- Location: `%LOCALAPPDATA%\wisp\signals` (never sent off your PC)
- Retention: 60 days; old signals are deleted when you run `wisp pending`, `wisp evolve`, `wisp later`, or confirm `approve` / `reject` / `edit`

| To | Run |
|---|---|
| Pause / resume collection | `wisp privacy pause` / `wisp privacy resume` |
| Consent / refuse | `wisp privacy consent` / `wisp privacy consent --no` |
| See what is stored | `wisp privacy show` |
| Delete collected data | `wisp privacy wipe` |
| Turn optional hooks off | `wisp init --without reply-guard,compact-handoff` |
| Remove all hooks | `wisp uninstall` |

## Update and uninstall

```powershell
wisp update       # shows incoming commits; on approval, fast-forwards and syncs
wisp uninstall
```

- If `wisp update` says skills changed, run `wisp init` again.
- Update a pack with `wisp packs install <name>` (if you added or edited files, the old folder is moved whole to `~/.wisp/backup/packs/`). If the skills folder is a junction to another drive and the move fails, the folder goes to `wisp-pack-backup/` next to the real skills folder on that drive, and wisp prints the path.
- If you edited the `evolve` skill, the Codex rules or an agent definition file, `wisp init` and `wisp uninstall` save a copy in `~/.wisp/backup/files/` before they overwrite or delete it, and print the path.
- `wisp uninstall` removes the hooks, the `evolve` skill, the managed blocks, installed packs, the `wisp` command, the PATH entry and the `.wisp-bak` backups. If a step fails, the `wisp` command and the PATH entry stay. Fix the cause and run `wisp uninstall` again.
- Your profile (`~/.wisp/profile`), collected data, and backups (`~/.wisp/backup/`, `wisp-pack-backup/`) stay. To delete collected data, run `wisp privacy wipe` **first**.

## Known limitations

- Windows only.
- Codex hooks are unverified. Codex does not run a hook until you trust it.
- Only Claude gets the hook notice. For other agents use `wisp pending` or `wisp status`.
- Proposals exist only after you run `/evolve`.
- The optional hooks, agent definitions and the 3 optional plugins have not been verified in live agent sessions.
- Pack skills have not been verified in Codex or Antigravity.
- Without the `py` launcher, wisp refuses to create `wisp.cmd` if the Python path is still non-ASCII after replacing `%LOCALAPPDATA%` / `%USERPROFILE%`.
- While expired signals are being pruned, a single concurrent new signal may be dropped.
- Pack downloads have no transfer or temporary disk cap (the 5 MB / 500-file check runs after download).
- In the optional plugins, `secret-guard` blocks `Grep` only when `path` points to a secret file, not folder-wide searches or searches selecting a secret file with `glob`.

## License

[MIT](LICENSE). Third-party code and text inside a pack follow the `LICENSE` / `NOTICE` in that pack's folder. External packs follow their own repository's license.
