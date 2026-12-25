# BG3Loc

[繁體中文](README.zh-TW.md)

BG3Loc is the translation tool behind the Traditional Chinese (Taiwan) retranslation of *Baldur's Gate 3*: it extracts the localization text from your own copy of the game, hands it to AI agents (Codex, Claude Code, …), checks the result, and packages it as a mod PAK holding only your translations.

## Two ways to use it

| | Players | Advanced users (this tool) |
|---|---|---|
| What you get | Our finished mod PAK | The BG3Loc tool |
| What you do | Put the PAK in the Mods folder | Extract from your own game, translate with AI agents |
| Result | Mod PAK | Your own mod PAK (`install-mod` installs it) |

### Players: install the ready-made mod

1. Download `BG3LocRetranslation.pak` from [Releases](https://github.com/CassiaLin/bg3loc/releases) (tags `mod-v…`).
2. Put it in `%LOCALAPPDATA%\Larian Studios\Baldur's Gate 3\Mods\` and set the game language to Traditional Chinese.
3. Restart the game. No need to enable it in the mod manager; game files are not changed. To remove it, delete the PAK.

An unofficial fan translation, made with AI agents and then reviewed; not affiliated with Larian Studios. The MIT license covers this tool's code only, not the mod: it is free to use, but please do not re-upload it elsewhere; share the Releases link instead.

The rest of this page is for advanced users.

- **Everything before translation is produced by code**: extraction, classification (spells, items, quests, dialogue, …), dialogue lines in story order, speaker names, markup protection and batching. The AI only translates.
- **Agents can relay or work in parallel**: progress, terms and examples live in files; when one agent runs out of quota, another continues.
- **Game files are never modified**: the result is a mod PAK with only your translations, installed into your user Mods folder.

> Status: `1.4.0`. Tested on Windows 11 with game build 25605617: extraction, translation, rebuild, and the rebuilt text showing in game.

## Requirements

- Windows, Python 3.11 or 3.12, Git
- Your own *Baldur's Gate 3* installation
- [LSLib](https://github.com/Norbyte/lslib/releases), obtained separately (`Divine.exe` with `LSLib.dll` next to it)
- A file-reading AI agent: [Codex CLI](https://developers.openai.com/codex) or [Claude Code](https://claude.com/claude-code)

## Install

```powershell
git clone https://github.com/CassiaLin/bg3loc.git
cd bg3loc
py -3.12 -m venv venv
.\venv\Scripts\pip install -e .
$env:BG3LOC_DIVINE_EXE = '<LSLib folder>\Divine.exe'
```

## Workflow

### 1. Extract translation material

```powershell
.\venv\Scripts\python.exe -m bg3loc ai extract --game-dir '<BG3 install folder>' --output '<new workspace folder>'
```

- The game's language files must be the **official originals** (if you installed a modified file, verify game files in Steam first).
- The workspace path must not contain folders starting with `.` (LSLib's packager skips their files).
- The first run takes about 6 minutes (most of it reading the dialogue trees); reuse its results with `--dialogue` and `--speakers`.
- `--glossary` imports locked terms (JSONL `{english, zh_tw}`, JSON or CSV); [examples/glossary-verified.jsonl](examples/glossary-verified.jsonl) holds 73 core D&D 5e terms.

The workspace then contains `AGENTS.md`/`CLAUDE.md` (agent rules), `batches\` (about 1,100 batches of ~6,000 tokens), `terms.json` and `skipped.jsonl` (internal strings left out automatically).

### 2. Let agents translate

Open an agent in the workspace and tell it:

> Read AGENTS.md and start translating with agent name codex. Follow the continuous work rules and keep going.

The agent repeats: `ai next` claims a batch → translate → `ai submit` checks markup, parameters, punctuation, Taiwan usage and term consistency → next batch. Rejected rows get an automatic retry file.

- **Relay**: when quota runs out, close it and start another agent with a different name; a half-done batch is released after 2 hours.
- **Parallel**: several agents with different names can share one workspace without duplicating batches.
- **Terms**: agents register new proper nouns themselves; the first registration wins and every agent must follow it.
- **Progress**: `.\venv\Scripts\python.exe -m bg3loc ai status --dir <workspace>`

### 3. Review terms (after translating)

```powershell
.\venv\Scripts\python.exe -m bg3loc ai terms export --dir <workspace>
# fill the 改成 (change to) column in terms-review.csv
.\venv\Scripts\python.exe -m bg3loc ai terms apply <workspace>\terms-review.csv --dir <workspace>
```

Every sentence using a changed term is updated and listed.

### 4. Put it in the game

```powershell
.\venv\Scripts\python.exe -m bg3loc ai install-mod --dir <workspace>
```

Builds a mod PAK containing only your translated lines and copies it into `%LOCALAPPDATA%\Larian Studios\Baldur's Gate 3\Mods\`. Restart the game and it takes effect; there is nothing to enable in the mod manager (the mod does not appear there). Game files are not modified, and the mod can be shared because it holds only your own translations. Run it again after more translating to update it.

- To remove: `.\venv\Scripts\python.exe -m bg3loc ai uninstall-mod --dir <workspace>`, or delete the PAK.
- Only the mod file, without installing: `ai mod --dir <workspace>`.

Tested in game: a language-only mod placed in the Mods folder overrides the official text of the main menu. In-game screens are expected to behave the same but have not been checked yet.

### Alternative: rebuild the whole language file

```powershell
.\venv\Scripts\python.exe -m bg3loc ai build --dir <workspace>
```

Output: `<workspace>\output\<time>\ChineseTraditional.pak`, a full language file that also carries every untouched official line, **for your own use only**. To use it, close the game, back up `<BG3>\Data\Localization\ChineseTraditional\ChineseTraditional.pak` and overwrite it; restore by putting the backup back or verifying game files in Steam (game updates also restore it). If the game's language files changed since extraction, build refuses and asks for a new extraction.

## Notes

- The PAK from `ai build` contains unchanged official translations: **for your own use only, do not distribute it**. The mod PAK holds only your translations.
- Keep game files, English source text, official translations and the workspace's `batches\`, `tasks\` and `_bg3loc\` out of public places. Only your own translations (`_bg3loc\done\`) and `terms.json` are fine to back up privately.
- The MIT license covers this tool's code only, not game text, official translations or LSLib.

## Documentation

- [AI translation workflow spec and processing steps](docs/ai-workflow.md) (Traditional Chinese)
- Low-level commands (`scan`, `extract`, `validate`, `rebuild`): [command reference](docs/cli/)
- Older workflows (production, research, review, workflow) were removed in November 2026; they remain in the git history.
