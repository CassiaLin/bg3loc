# Changelog

[繁體中文（台灣）](CHANGELOG.zh-TW.md)

## Unreleased

- Dual-mode docs: the README is split into player mode and developer mode; advanced usage moved to [docs/DEVELOPER_GUIDE.en.md](docs/DEVELOPER_GUIDE.en.md); added [docs/TRANSLATION_NOTICE.md](docs/TRANSLATION_NOTICE.md).
- New player installer `Install_TW_Mod.bat` (`player/install_mod.ps1`): uses only the PowerShell built into Windows to download the latest mod PAK from Releases, verify its SHA-256 and put it in the Mods folder; also shows status, updates and removes.
- Two modes, one output: players get a finished mod PAK (published separately); advanced users use this tool and end with their own mod PAK via `install-mod`.
- Removed from this repository: the bundled translation pack (`translations/`, `glossary/`), the `player` command, `ai export-pack`, `Install_TW_Mod.bat` and `tools/package_public.py`. The core glossary stays at `examples/glossary-verified.jsonl`.
- New `ai revise`: replace accepted translations after review, with the same checks as `submit` and a before/after report.
- `ai revise` accepts `uid: {ContentUid: zh}` to give some uids of a merged row their own text, for the same English used in different senses; kept by carry-over and start packs.
- Removed the low-level `install` command (it overwrote the game's official language file); use `ai install-mod`. Its recovery notes (docs/installer-recovery.md, referenced below) are removed too.
- New `ai extract --carry-from`: after a game update, start a workspace from the older one, keeping rows whose English is unchanged.

## 1.4.0 - 2026-11-20

### Added and changed
- New `bg3loc ai`: compact JSONL batches for AI agents (ordered by category and dialogue tree with resolved speaker names, `<tN>` markup protection, and deduplicated short strings), supporting multi-agent relay, parallel batch claims, term registration, and submit validation (markup, parameters, punctuation, Taiwan usage, term consistency).
- New `ai mod` and `install-mod` / `uninstall-mod`: builds lightweight shareable Mod PAKs containing only translated lines and atomically installs/tracks them in `%LOCALAPPDATA%\Larian Studios\Baldur's Gate 3\Mods\` via SHA-256 verification without touching game files or `modsettings.lsx`.
- Term checking improvements: ordinary lowercase English words are automatically treated as non-enforced `hint`s, and shorter terms occurring solely inside longer registered terms are no longer redundantly enforced.
- First extraction cut from ~40 minutes to ~6 minutes (`ai.classify` reads game text files directly).
- Included expanded core D&D 5e / BG3 glossary at [examples/glossary-verified.jsonl](examples/glossary-verified.jsonl) (73 entries) and packaged `examples/` in source distributions.
- Removed the older workflows and everything only they used: `build`, `research`, `review`, `production`, `translation-state`, `workflow`, `project`, and their tests, schemas, examples, scripts, and docs. Low-level `scan`, `extract`, `validate`, `rebuild`, and `install` remain. See [docs/ai-workflow.md](docs/ai-workflow.md). Document links in earlier version entries refer to files kept in the git history before this change.

### Deployment, integrity, and recovery hardening
- Added Windows local-NTFS no-clobber deployment safeguards, durable-intent file flushes, explicit identity-bound recovery, and non-Windows write refusal (see [docs/installer-recovery.md](docs/installer-recovery.md)).
- Retained canonical locale checks, scan-bound PAK freshness, and complete repack entry/SHA checks; bumped package/runtime version to `1.4.0`.

### Full-corpus verification (Windows 11, Build 25605617)
- Completed 100% translation across all `1,139` batches (`218,313` rows covering `230,923` game UIDs and `7,351` registered terms) via `claude`, `codex`, and `agy` relay, reviewed all `316` flagged rows with consistency and bilingual constructed-language updates, and packaged/installed `BG3LocRetranslation.pak` in game.
- See [docs/releases/v1.4.0.md](docs/releases/v1.4.0.md).

## 1.3.0 - 2026-09-28

### Added
- A production workflow for larger localization projects: functional classification, category-aware batching, and resumable execution with an OpenAI-compatible provider.
- QA routes (PASS / RETRY / REVIEW / FAIL), human review decisions, and completion-gated finalize/rebuild.

### Reliability and safety
- Bounded retry pacing with `Retry-After` and exponential backoff for temporary provider failures.
- Explicit decisions for unclassified rows; they are not silently treated as translated.

### Reporting
- Read-only progress and error reports, provider-reported token usage, and optional estimates using user-supplied prices.

### Documentation and public release
- Newcomer, ruleset, and troubleshooting guides, plus a fictional end-to-end smoke demo that does not create installable game content.
- A new public Git history containing the sanitized product tree rather than private development ancestry or game-derived corpus.

### Validation
- 464 tests and 75 subtests passed on the public repository; wheel and source distribution clean-room demos passed.


## 1.2.0 - 2026-09-27

### Added
- Added a large-scale translation production workflow for tens or hundreds of thousands of `ContentUid` rows.
- Added deterministic functional classification and category-aware batching.
- Added resumable translation execution state with provider attempt history, retry, lease, and recovery.
- Added automatic QA routing: PASS / RETRY / REVIEW / FAIL.
- Added production completion and a merge-ready bridge so only safe rows can enter rebuild.
- Added human REVIEW resolution: accept the current candidate or revise it; revised output must pass QA again.
- Added auditable `assign`, `exclude`, and `pending` decisions for `other / unclassified` rows.

### Safety and reproducibility
- Every `ContentUid` keeps one production owner; batches, provider requests, and review queues never create a second translation job.
- Human REVIEW approval is bound to the QA ruleset, QA input hash, and output hash; any change invalidates the old approval.
- The resolved classification ledger is bound into the batch fingerprint through its SHA-256.
- Explicitly excluded rows are exported separately from still-unresolved rows.

### Acceptance
- LSTP-01A through 01F: accepted.
- Public Large-Scale Workflow Integration 02A: complete.
- Production Human Review Resolution 02B: accepted.
- Unclassified Resolution Policy 02C: accepted.
- Final integrated regression: `408 passed`, `68 subtests passed`, `0 failed`.
## 1.1.0 - 2026-09-20

### Added
- Added the public end-to-end translation workflow and high-level project/workflow CLI.
- Added schema-backed project configuration and workflow state.
- Added `basic`, `context`, and `full` evidence profiles plus `standard` and `blind-first` translation strategies.
- Added explicit ContentUid scope for small or controlled translation projects.
- Added Bark, Quest, UI/Skill, multilingual, and Taiwan-usage review workflows.
- Added reproducible research mapping generated from the user's own BG3 installation.
- Hardened release packaging so source distributions include public documentation and schemas.

### Acceptance
- E2E-01A through 01F completed.
- Windows clean-room real-game workflow passed scan / extract / prepare / validate / rebuild / install dry-run.
- Release regression baseline at the time: `294 passed`.

## 1.0.0 - 2026-09-11

### Added
- Complete `scan` → `extract` → `build` → `validate` → `rebuild` → `install` processing workflow.
- Works with any game language pairs found in your game without being forced to use specific ones.
- Different ways to translate: basic, with context, or translating without seeing the original translation first.
- Support for Excel (XLSX) and spreadsheet (CSV) translation files that keep the original text safe and make sure game codes aren't broken.
- Checks to make sure the game's compressed package files are rebuilt correctly.
- Safe testing mode (`install --dry-run`), automatic backups, safety checks, and the ability to undo changes.
- Passed real testing on Windows with the ability to completely undo the changes.
- Tested and works with translating English to French as a proof of concept.
- Standard MIT license.

### Platform and validation status
- Windows 11 is the primary tested platform.
- Requires Python 3.11 or newer (tested on 3.12).
- Requires `Divine.exe` (a third-party unpacking tool from LSLib 1.20.4) on Windows.
- Linux/Proton and macOS have not been fully tested yet.
- We do not guarantee it works on every single system.

### Data boundary
- We do not share official Baldur's Gate 3 text or translation files.
- You must get the game's language files directly from your own game.
- You must download the third-party unpacking tool separately.

## 1.0.0-rc1 - 2026-09-10

### Added
- The full `scan` → `extract` → `build` → `validate` → `rebuild` → `install` processing workflow.
- Basic, context, and blind-first translation modes.
- Works with whatever languages you have installed.
- Can automatically find where Baldur's Gate 3 is installed on Steam.
- Added support for the third-party unpacking tool (LSLib).
- Added CSV and XLSX spreadsheet formats for translation.
- Added checks to protect game codes and formatting.
- Safe testing, backups, and undo features.

### Validation and safety
- Tested the Windows 11 processing workflow on a real Steam game.
- Tested the full process from `scan` to `install`, including undoing the changes.
- Added safety checks so the backend tool stops if something is wrong, rather than pretending it worked.
- Cleaned up warning messages when you only translate part of the text.

### Current validated environment
- Windows 11 is our main testing platform.
- Python 3.12 is tested; Python 3.11+ is supported.
- LSLib 1.20.4 is our tested third-party unpacking tool.
- Steam version of Baldur's Gate 3 is our tested game version.

### Current limitations
- Linux/Proton and macOS are not fully tested.
- This test version doesn't mean it works on all platforms.

### Data boundary
- We do not share official game text.
- You extract game files from your own game.
- You get the third-party unpacking tool separately.
