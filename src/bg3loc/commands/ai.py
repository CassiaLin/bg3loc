"""`bg3loc ai` — AI-agent translation workspace (default player workflow)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = subparsers.add_parser("ai", help="Extract compact AI translation material, hand it to agents, rebuild")
    sub = p.add_subparsers(dest="ai_command", metavar="ACTION", required=True)

    ex = sub.add_parser("extract", help="Create a new translation workspace from your game")
    ex.add_argument("--game-dir", help="BG3 install folder (auto-detected from Steam if omitted)")
    ex.add_argument("--output", required=True, help="New, empty workspace folder")
    ex.add_argument("--source", default="English")
    ex.add_argument("--target", default="ChineseTraditional")
    ex.add_argument("--budget", type=int, default=6000, help="Approximate input tokens per batch (default 6000)")
    ex.add_argument("--research", default="auto",
                    help="'auto' classifies text from game data (seconds), 'off' skips it, or a legacy research-mappings.jsonl path")
    ex.add_argument("--dialogue", default="auto",
                    help="'auto' exports dialogue trees to order lines, 'off' skips it, or a dialogue-audit output folder")
    ex.add_argument("--speakers", default="auto",
                    help="'auto' resolves speaker names from game character data, 'off' keeps slot labels, "
                         "or a speaker-names.json path")
    ex.add_argument("--style", help="Markdown style guide appended to AGENTS.md")
    ex.add_argument("--glossary", help="Locked terms: JSONL {english, zh_tw}, JSON {en: zh} or CSV en,zh")
    ex.add_argument("--carry-from", help="Older workspace (after a game update) or start pack (from export-start); "
                                         "rows whose English is unchanged keep their translation")
    ex.set_defaults(handler=_extract)

    for name, helptext in (("next", "Claim the next batch for an agent"), ("status", "Show progress")):
        q = sub.add_parser(name, help=helptext)
        q.add_argument("--dir", default=".", help="Workspace folder (default: current folder)")
        if name == "next":
            q.add_argument("--agent", required=True, help="Agent name, e.g. codex, claude, agy")
            q.add_argument("--lease", type=int, default=120, help="Minutes before an unfinished claim is released")
            q.add_argument("--category", help="Only claim batches of this category (e.g. ui, spell, dialogue)")
        q.set_defaults(handler=_next if name == "next" else _status)

    s = sub.add_parser("submit", help="Check and accept a returned batch")
    s.add_argument("file", help="Return file (JSONL, one {\"id\",\"zh\"} per line)")
    s.add_argument("--dir", default=".")
    s.add_argument("--agent", required=True)
    s.add_argument("--batch", help="Batch id (default: taken from the file name)")
    s.set_defaults(handler=_submit)

    rv = sub.add_parser("revise", help="Replace accepted translations after review (checked like submit)")
    rv.add_argument("file", help="JSONL, one {\"batch\",\"id\",\"zh\"[,\"before\",\"noterm\",\"resolve\",\"uid\"]} per line; resolve=true clears the q flag; uid={ContentUid: zh} gives some of the row's uids their own text")
    rv.add_argument("--dir", default=".")
    rv.add_argument("--agent", required=True, help="Who made the revision")
    rv.add_argument("--note", default="", help="Reason, kept with each revised row")
    rv.set_defaults(handler=_revise)

    es = sub.add_parser("export-start", help="Write a start pack (Chinese and terms, no English) for extract --carry-from")
    es.add_argument("--dir", default=".")
    es.add_argument("--output", required=True, help="New .jsonl.gz file")
    es.set_defaults(handler=_export_start)

    b = sub.add_parser("build", help="Validate accepted translations and rebuild language files")
    b.add_argument("--dir", default=".")
    b.add_argument("--output", help="New output folder (default: <workspace>/output/<time>)")
    b.set_defaults(handler=_build)

    m = sub.add_parser("mod", help="Build a shareable mod PAK with only this workspace's translations")
    m.add_argument("--dir", default=".")
    m.add_argument("--output", help="New output folder (default: <workspace>/output/mod-<time>)")
    m.add_argument("--name", help="Module display name (kept for later builds)")
    m.add_argument("--folder", help="Module folder id, ASCII letters/digits/underscore (kept for later builds)")
    m.add_argument("--author", default="BG3Loc")
    m.set_defaults(handler=_mod)

    im = sub.add_parser("install-mod", help="Build the mod PAK and copy it into the game's Mods folder (game files untouched)")
    im.add_argument("--dir", default=".")
    im.add_argument("--mods-dir", help="Mods folder (default: %%LOCALAPPDATA%%/Larian Studios/Baldur's Gate 3/Mods)")
    im.add_argument("--name", help="Module display name (kept for later builds)")
    im.add_argument("--folder", help="Module folder id, ASCII letters/digits/underscore (kept for later builds)")
    im.add_argument("--author", default="BG3Loc")
    im.set_defaults(handler=_install_mod)

    um = sub.add_parser("uninstall-mod", help="Delete the mod PAK this workspace installed")
    um.add_argument("--dir", default=".")
    um.add_argument("--force", action="store_true", help="Delete even if the installed file was replaced since")
    um.set_defaults(handler=_uninstall_mod)

    ar = sub.add_parser("appearance", help="List character-creation option names (hair, horns, tattoos, colours...) "
                                           "by slot for review, read from the game's data")
    ar.add_argument("--dir", default=".")
    ar.add_argument("--output", help="JSONL path (default: <workspace>/review/appearance.jsonl)")
    ar.set_defaults(handler=_appearance)

    it = sub.add_parser("items", help="List item names next to their descriptions and book texts for review, "
                                      "read from the game's data")
    it.add_argument("--dir", default=".")
    it.add_argument("--output", help="JSONL path (default: <workspace>/review/items.jsonl)")
    it.add_argument("--mismatch-only", action="store_true",
                    help="Only names whose book title is translated differently")
    it.set_defaults(handler=_items)

    d = sub.add_parser("docs", help="Rewrite AGENTS.md/CLAUDE.md with the current rules")
    d.add_argument("--dir", default=".")
    d.set_defaults(handler=_docs)

    t = sub.add_parser("terms", help="Review registered terms")
    tsub = t.add_subparsers(dest="terms_command", metavar="ACTION", required=True)
    te = tsub.add_parser("export", help="Write a CSV review table of all terms")
    te.add_argument("--dir", default=".")
    te.add_argument("--output", help="CSV path (default: <workspace>/terms-review.csv)")
    te.set_defaults(handler=_terms_export)
    ta = tsub.add_parser("apply", help="Apply the change-to column of a reviewed CSV to all translations")
    ta.add_argument("table")
    ta.add_argument("--dir", default=".")
    ta.set_defaults(handler=_terms_apply)


def _emit(obj: dict[str, Any]) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # agents parse this; never cp950
    except (AttributeError, ValueError):
        pass
    # Compact single-line JSON keeps long agent sessions small.
    print(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))


def _guard(fn):
    def run(args: argparse.Namespace) -> int:
        from bg3loc.ai.workspace import WorkspaceError
        try:
            _emit(fn(args))
            return 0
        except WorkspaceError as exc:
            _emit({"status": "error", "code": exc.code, "message": exc.message})
            return 2
        except Exception as exc:  # pipeline stages raise their own failure types
            key = getattr(exc, "key", type(exc).__name__)
            _emit({"status": "error", "code": key, "message": getattr(exc, "message", str(exc))})
            return 2
    return run


def _log(msg: str) -> None:
    try:
        sys.stderr.reconfigure(encoding="utf-8")  # progress text is Chinese; avoid cp950 mojibake
    except (AttributeError, ValueError):
        pass
    print(msg, file=sys.stderr, flush=True)


@_guard
def _extract(args):
    from bg3loc.ai.pipeline import extract
    meta = extract(
        Path(args.game_dir) if args.game_dir else None,
        Path(args.output),
        source=args.source,
        target=args.target,
        budget=args.budget,
        research=args.research,
        dialogue=args.dialogue,
        speakers=args.speakers,
        style=Path(args.style) if args.style else None,
        glossary=Path(args.glossary) if args.glossary else None,
        carry_from=Path(args.carry_from) if args.carry_from else None,
        log=_log,
    )
    return {
        "status": "EXTRACTED",
        "workspace": str(Path(args.output).resolve()),
        "rows": meta["units"],
        "uids": meta["uids"],
        "batches": len(meta["batches"]),
        "skipped": meta["skipped"],
        "classification": meta["classification"],
        **({"carried": meta["carried"]} if "carried" in meta else {}),
        "next": f'把 AI agent 開在 {Path(args.output).resolve()}，請它照 AGENTS.md 工作',
    }


@_guard
def _next(args):
    from bg3loc.ai.workspace import Workspace
    return Workspace(Path(args.dir)).next(args.agent, args.lease, args.category)


@_guard
def _submit(args):
    from bg3loc.ai.workspace import Workspace
    return Workspace(Path(args.dir)).submit(Path(args.file), args.agent, args.batch)


@_guard
def _status(args):
    from bg3loc.ai.workspace import Workspace
    return Workspace(Path(args.dir)).status()


@_guard
def _build(args):
    from bg3loc.ai.pipeline import build
    return build(Path(args.dir), Path(args.output) if args.output else None, log=_log)


@_guard
def _terms_export(args):
    from bg3loc.ai.workspace import Workspace
    ws = Workspace(Path(args.dir))
    return ws.terms_export(Path(args.output) if args.output else ws.root / "terms-review.csv")


@_guard
def _terms_apply(args):
    from bg3loc.ai.workspace import Workspace
    return Workspace(Path(args.dir)).terms_apply(Path(args.table))


@_guard
def _export_start(args):
    from bg3loc.ai.workspace import Workspace
    return Workspace(Path(args.dir)).export_start(Path(args.output))


@_guard
def _revise(args):
    from bg3loc.ai.workspace import Workspace
    return Workspace(Path(args.dir)).revise(Path(args.file), args.agent, args.note)


@_guard
def _appearance(args):
    from bg3loc.ai.pipeline import appearance_review
    return appearance_review(Path(args.dir), Path(args.output) if args.output else None, log=_log)


@_guard
def _items(args):
    from bg3loc.ai.pipeline import items_review
    return items_review(Path(args.dir), Path(args.output) if args.output else None,
                        args.mismatch_only, log=_log)


@_guard
def _docs(args):
    from bg3loc.ai.workspace import Workspace
    return Workspace(Path(args.dir)).write_docs()


@_guard
def _mod(args):
    from bg3loc.ai.modpak import build_mod
    return build_mod(Path(args.dir), Path(args.output) if args.output else None,
                     name=args.name, folder=args.folder, author=args.author, log=_log)


@_guard
def _install_mod(args):
    from bg3loc.ai.modpak import install_ai
    return install_ai(Path(args.dir), Path(args.mods_dir) if args.mods_dir else None,
                      name=args.name, folder=args.folder, author=args.author, log=_log)


@_guard
def _uninstall_mod(args):
    from bg3loc.ai.modpak import uninstall_ai
    return uninstall_ai(Path(args.dir), args.force)
