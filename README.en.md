# Baldur's Gate 3 — Traditional Chinese (Taiwan) retranslation

[繁體中文](README.md)

An unofficial fan retranslation. All 230,921 lines of dialogue, quests, spells, items and UI are retranslated from English: meaningful names are translated by meaning, transliterated names use forms common in Taiwan or the renderings players already know, and rules terms follow tabletop D&D (see the [D&D rules terms](docs/DND_TERMS.en.md)). See the [naming principles](docs/NAMING_GUIDE.en.md), the [voice principles](docs/VOICE_GUIDE.en.md) and the [UI and game-mechanic strings](docs/UI_STRINGS.en.md).

There are two ways to use this project:

- **Player mode**: download our finished mod and play.
- **Developer mode**: use the BG3Loc tool in this repo to extract the text from your own game and have AI agents translate it your way.

## Player mode: install and play

Requires Windows 10/11 and your own copy of *Baldur's Gate 3* (matching the 2026-12-10 game update). Nothing else to install.

1. On this page choose "Code → Download ZIP" and extract it to any folder
2. Close the game and double-click `Install_TW_Mod.bat`
3. Enter `1` to install
4. Set the game language to **Traditional Chinese** and restart the game. No need to enable anything in the mod manager

Run it again and enter `1` to update when a new version is out; enter `3` to remove the mod.

> Windows may warn about a downloaded batch file. After checking it comes from this repo, choose "More info → Run anyway".

The installer ([player/install_mod.ps1](player/install_mod.ps1)) uses only the PowerShell built into Windows: it downloads the latest `BG3LocRetranslation.pak` from this repo's [Releases](https://github.com/CassiaLin/bg3loc/releases), verifies its SHA-256 and puts it in `%LOCALAPPDATA%\Larian Studios\Baldur's Gate 3\Mods\`.

If you prefer not to run the batch file, download the PAK from Releases yourself and put it in that folder; delete it to remove the mod.

## Developer mode: translate it yourself

To change wording, fill gaps or retranslate everything:

1. BG3Loc extracts the text from your game, classifies it, puts dialogue in story order and splits it into batches
2. You translate with an AI tool (Claude Code, Codex, …); the workspace includes the agent instructions, and every batch is checked for markup, punctuation, Taiwan usage and term consistency
3. It packages a mod PAK holding only your translations and installs it into the game

Requires Python, Git, [LSLib](https://github.com/Norbyte/lslib/releases) and an AI agent. See the [developer guide](docs/DEVELOPER_GUIDE.en.md).

## Notes

- Neither mode **modifies game files**: the mod sits in your user Mods folder, and deleting it restores the official Chinese text.
- The mod holds Chinese translations only, no English source or official translations; anything not covered shows the official Traditional Chinese.
- After a major game update some lines may show the official text until the mod is updated.

## Reporting problems

Report translation errors or install problems in this repo's [Issues](https://github.com/CassiaLin/bg3loc/issues), with the line or a screenshot and where it appears. Please do not upload game files.

## License and notice

An unofficial fan translation, made with AI agents and then reviewed; not affiliated with Larian Studios. The tool's code is under the [MIT License](LICENSE); the mod is not covered by MIT: it is free to use, but please do not re-upload it elsewhere; share the Releases link instead. See the [translation and third-party rights notice](docs/TRANSLATION_NOTICE.md) (Traditional Chinese).
