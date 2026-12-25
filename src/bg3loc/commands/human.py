"""`bg3loc human` — CSV translation material for people, then check and rebuild."""
from __future__ import annotations

import argparse
from pathlib import Path

from bg3loc.commands.ai import _guard, _log


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = subparsers.add_parser("human", help="Export CSV translation material for people, check it, rebuild")
    sub = p.add_subparsers(dest="human_command", metavar="ACTION", required=True)

    ex = sub.add_parser("extract", help="Create a new human translation workspace (CSV files) from your game")
    ex.add_argument("--game-dir", help="BG3 install folder (auto-detected from Steam if omitted)")
    ex.add_argument("--output", required=True, help="New, empty workspace folder")
    ex.add_argument("--source", default="English")
    ex.add_argument("--target", default="ChineseTraditional")
    ex.add_argument("--rows", type=int, default=5000, help="Approximate rows per CSV file (default 5000)")
    ex.add_argument("--research", default="auto", help="'auto', 'off', or a legacy research-mappings.jsonl path")
    ex.add_argument("--dialogue", default="auto", help="'auto', 'off', or a previous dialogue export folder")
    ex.add_argument("--speakers", default="auto", help="'auto', 'off', or a previous speaker-names.json")
    ex.set_defaults(handler=_extract)

    c = sub.add_parser("check", help="Validate the filled translation cells and write the check report CSV")
    c.add_argument("--dir", default=".")
    c.add_argument("--report", help="Report path (default: the check report CSV in the workspace)")
    c.set_defaults(handler=_check)

    b = sub.add_parser("build", help="Rebuild the language file from the filled CSV files")
    b.add_argument("--dir", default=".")
    b.add_argument("--output", help="Output folder (default: <workspace>/output/<time>)")
    b.add_argument("--skip-invalid", action="store_true", help="Build with the valid rows only instead of refusing")
    b.set_defaults(handler=_build)

    def mod_args(sp):
        sp.add_argument("--dir", default=".")
        sp.add_argument("--skip-invalid", action="store_true", help="Use the valid rows only instead of refusing")
        sp.add_argument("--name", help="Module display name (kept for later builds)")
        sp.add_argument("--folder", help="Module folder id, ASCII letters/digits/underscore (kept for later builds)")
        sp.add_argument("--author", default="BG3Loc")

    m = sub.add_parser("mod", help="Build a shareable mod PAK with only the translated rows")
    mod_args(m)
    m.add_argument("--output", help="New output folder (default: <workspace>/output/mod-<time>)")
    m.set_defaults(handler=_mod)

    im = sub.add_parser("install-mod", help="Build the mod PAK and copy it into the game's Mods folder (game files untouched)")
    mod_args(im)
    im.add_argument("--mods-dir", help="Mods folder (default: %%LOCALAPPDATA%%/Larian Studios/Baldur's Gate 3/Mods)")
    im.set_defaults(handler=_install_mod)

    um = sub.add_parser("uninstall-mod", help="Delete the mod PAK this workspace installed")
    um.add_argument("--dir", default=".")
    um.add_argument("--force", action="store_true", help="Delete even if the installed file was replaced since")
    um.set_defaults(handler=_uninstall_mod)


@_guard
def _extract(args):
    from bg3loc.human import extract
    meta = extract(
        Path(args.game_dir) if args.game_dir else None,
        Path(args.output),
        source=args.source,
        target=args.target,
        rows_per_file=args.rows,
        research=args.research,
        dialogue=args.dialogue,
        speakers=args.speakers,
        log=_log,
    )
    root = Path(args.output).resolve()
    return {
        "status": "EXTRACTED",
        "workspace": str(root),
        "rows": meta["rows"],
        "uids": meta["uids"],
        "files": len(meta["files"]),
        "skipped": meta["skipped"],
        "next": f"翻譯素材在 {root / 'csv'}，填寫方式見 {root / '說明.md'}",
    }


@_guard
def _check(args):
    from bg3loc.human import check
    return check(Path(args.dir), Path(args.report) if args.report else None)


@_guard
def _build(args):
    from bg3loc.human import build
    return build(Path(args.dir), Path(args.output) if args.output else None, args.skip_invalid, _log)


@_guard
def _mod(args):
    from bg3loc.ai.modpak import build_human_mod
    return build_human_mod(Path(args.dir), Path(args.output) if args.output else None, skip_invalid=args.skip_invalid,
                           name=args.name, folder=args.folder, author=args.author, log=_log)


@_guard
def _install_mod(args):
    from bg3loc.ai.modpak import install_human
    return install_human(Path(args.dir), Path(args.mods_dir) if args.mods_dir else None, skip_invalid=args.skip_invalid,
                         name=args.name, folder=args.folder, author=args.author, log=_log)


@_guard
def _uninstall_mod(args):
    from bg3loc.ai.modpak import uninstall_human
    return uninstall_human(Path(args.dir), args.force)
