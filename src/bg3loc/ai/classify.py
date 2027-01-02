"""Classify localization lines from the game's own data files.

Reads only what the AI workflow needs, straight from the PAKs:

- stats entries (``Public/*/Stats/Generated/Data/*.txt``): spell, passive and
  status names and descriptions, grouped by entry;
- quest journal (``Story/Journal/**/*.lsx``);
- UI layouts (``GUI/**/*.xaml``);
- character-creation options (``Public/*/CharacterCreation*/*.lsx``): the
  display names of hairstyles, beards, horns, tattoos, colours and so on, grouped
  by their slot (``SlotName``/``MaterialType``) so that context-less option
  names are translated as options, not as ordinary words;
- ambient barks: lines of the point-and-click bark dialogues, taken from the
  dialogue export that the pipeline already produces.

All of these are text resources, so nothing is converted. The result matches
what ``research scan`` + ``research map`` + ``units.classify_mappings`` gave
for these four mapping types, at a fraction of the time.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

from bg3loc.ai.units import NAME_FIELDS, _STAT_TYPES

HANDLE = re.compile(
    r"(?<![A-Za-z0-9_])(h[0-9a-f]{8}g[0-9a-f]{4}g[0-9a-f]{4}g[0-9a-f]{4}g[0-9a-f]{12})(?![A-Za-z0-9_])", re.I)
BARK_CONTAINER = re.compile(
    r"/Story/Dialogs(Binary)?/Global/BG_PointAndClick/GLO_BG_PointNClick_[^/]+_NarrativeArc_Start\.ls[fj]$", re.I)
_ENTRY = re.compile(r'^\s*new\s+entry\s+"([^"]+)"', re.I)
_TYPE = re.compile(r'^\s*type\s+"([^"]*)"', re.I)
_DATA = re.compile(r'^\s*data\s+"([^"]+)"\s+"(.*)"', re.I)
# Lower wins when one line is referenced from several kinds of resource.
PRIORITY = {"bark": 1, "appearance": 2, "quest": 2, "spell": 3, "passive": 3, "status": 3, "item": 3, "stats": 4, "ui": 5}


def resource_kind(path: str) -> str:
    low = path.replace("\\", "/").lower()
    if low.startswith("public/") and "/stats/generated/data/" in low and low.endswith(".txt"):
        return "stats"
    if "story/journal/" in low and low.endswith(".lsx"):
        return "quest"
    if ("gui/" in low or "content/ui/" in low) and low.endswith(".xaml"):
        return "ui"
    if low.startswith("public/") and re.search(r"/charactercreation(presets)?/[^/]+\.lsx$", low):
        return "appearance"
    return ""


# Regions whose options have no slot attribute of their own.
_APPEARANCE_REGIONS = {
    "charactercreationeyecolors": "EyeColor",
    "charactercreationhaircolors": "HairColor",
    "charactercreationskincolors": "SkinColor",
    "charactercreationaccessorysets": "AccessorySet",
}
_SLOT_ATTRS = ("SlotName", "MaterialType")


def appearance_lines(text: str) -> Iterator[tuple[str, str]]:
    """Yield (ContentUid, slot) for every option display name in a
    character-creation lsx file. The slot is the option's SlotName or
    MaterialType (Hair, Beard, Horns, Tattoo...), or the kind of preset list
    (EyeColor, HairColor, SkinColor, AccessorySet)."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return
    for region in root.iter("region"):
        fixed = _APPEARANCE_REGIONS.get(str(region.get("id", "")).casefold())
        for node in region.iter("node"):
            attrs = {a.get("id"): a for a in node.findall("attribute")}
            name = attrs.get("DisplayName")
            handle = name.get("handle", "") if name is not None else ""
            if not HANDLE.fullmatch(handle):
                continue
            slot = next((attrs[k].get("value", "") for k in _SLOT_ATTRS if k in attrs), "")
            if fixed == "AccessorySet":
                slot = f"{slot}Set" if slot else fixed
            yield handle, slot or fixed or "Other"


def discover(game: Path, backend, kinds: set[str] | None = None) -> list[tuple[Path, str, str]]:
    """(package, internal path, kind) of every resource to read, in a stable order."""
    found = []
    for package in sorted((game / "Data").glob("*.pak")):
        try:
            entries = backend.list_archive(package)
        except Exception:
            continue  # multipart continuations are read through their base archive
        for e in entries:
            path = e.path.replace("\\", "/")
            kind = resource_kind(path)
            if kind and (kinds is None or kind in kinds):
                found.append((package, path, kind))
    order = {"stats": 0, "quest": 1, "ui": 2, "appearance": 3}
    found.sort(key=lambda f: (order[f[2]], f[0].name.lower(), f[1].lower()))
    return found


def read_texts(game: Path, backend, resources: list[tuple[Path, str, str]],
               log: Callable[[str], None] = lambda m: None) -> Iterator[tuple[str, str, str]]:
    """Yield (internal path, kind, text). One LSLib process reads everything when
    PowerShell 7 is available; otherwise files are extracted one by one. Binary
    .lsf resources come back as LSX text."""
    probe = backend.probe() if hasattr(backend, "probe") else None
    lslib = probe.executable.parent if probe is not None and getattr(probe, "executable", None) else None
    pwsh = shutil.which("pwsh")
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        if os.name == "nt" and pwsh and lslib and (lslib / "LSLib.dll").is_file():
            inventory = tmp / "inventory.json"
            raw = tmp / "raw.jsonl"
            inventory.write_text(json.dumps([{"package": p.name, "resource": path} for p, path, _ in resources]),
                                 encoding="utf-8")
            subprocess.run([pwsh, "-NoProfile", "-File", str(Path(__file__).with_name("read_texts.ps1")),
                            "-Inventory", str(inventory), "-GameDir", str(game.resolve()),
                            "-LSLibDir", str(lslib.resolve()), "-Output", str(raw)],
                           check=True, stdout=subprocess.DEVNULL)
            texts: dict[tuple[str, str], str] = {}
            with raw.open(encoding="utf-8-sig") as f:
                for line in f:
                    rec = json.loads(line)
                    texts[(rec["package"], rec["resource"])] = rec["text"].lstrip("﻿")
            for p, path, kind in resources:
                yield path, kind, texts[(p.name, path)]
            return
        for n, (package, path, kind) in enumerate(resources, 1):
            dest = tmp / f"{n}{Path(path).suffix}"
            backend.extract_single_file(package, path, dest)
            if dest.suffix.lower() == ".lsf":
                lsx = dest.with_suffix(".lsx")
                backend.convert_resource(dest, lsx)
                dest.unlink(missing_ok=True)
                dest = lsx
            yield path, kind, dest.read_text(encoding="utf-8-sig", errors="replace")
            dest.unlink(missing_ok=True)
            if n % 100 == 0:
                log(f"遊戲資料 {n}/{len(resources)}")


def stats_lines(text: str) -> Iterator[tuple[str, str, str, str]]:
    """Yield (ContentUid, entry name, entry type, field name) of one stats file."""
    name, etype, pending = "", "", []
    for raw in text.splitlines():
        m = _ENTRY.match(raw)
        if m:
            for uid, field in pending:
                yield uid, name, etype, field
            name, etype, pending = m[1], "", []
            continue
        if not name:
            continue
        m = _TYPE.match(raw)
        if m:
            etype = m[1]
            continue
        m = _DATA.match(raw)
        if m:
            pending.extend((h.group(1), m[1]) for h in HANDLE.finditer(m[2]))
    for uid, field in pending:
        yield uid, name, etype, field


def classify_texts(texts: Iterable[tuple[str, str, str]]) -> dict[str, dict[str, Any]]:
    """One {cat, group, role, order} per ContentUid from (path, kind, text) triples."""
    best: dict[str, dict[str, Any]] = {}
    seq = 0

    def put(uid: str, cat: str, group: str, role: str) -> None:
        nonlocal seq
        cur = best.get(uid)
        if cur is None or PRIORITY[cat] < PRIORITY[cur["cat"]]:
            best[uid] = {"cat": cat, "group": group, "role": role, "order": seq}
        seq += 1

    for _path, kind, text in texts:
        if kind == "stats":
            for uid, entry, etype, field in stats_lines(text):
                put(uid, _STAT_TYPES.get(etype.casefold(), "stats"), entry,
                    "name" if field.casefold() in NAME_FIELDS else "desc")
        elif kind == "quest":
            for h in HANDLE.finditer(text):
                put(h.group(1), "quest", "", "")
        elif kind == "ui":
            for h in HANDLE.finditer(text):
                put(h.group(1), "ui", "", "name")
        elif kind == "appearance":
            for uid, slot in appearance_lines(text):
                put(uid, "appearance", slot, "name")
    return best


def classify_game(game: Path, backend, log: Callable[[str], None] = lambda m: None,
                  kinds: set[str] | None = None) -> dict[str, dict[str, Any]]:
    resources = discover(game, backend, kinds)
    log(f"讀取 {len(resources)} 個遊戲資料檔（數值、任務日誌、介面、創角外觀）……")
    return classify_texts(read_texts(game, backend, resources, log))


def bark_uids(dialogue_rows: Iterable[dict[str, Any]]) -> set[str]:
    """ContentUids spoken in the ambient bark dialogues (from dialogue occurrence rows)."""
    out = set()
    for r in dialogue_rows:
        if r.get("recordType") == "occurrence" and BARK_CONTAINER.search(
                str((r.get("provenance") or {}).get("sourceResource", "")).replace("\\", "/")):
            out.add(str(r["contentUid"]))
    return out


def mark_barks(classes: dict[str, dict[str, Any]], barks: Iterable[str]) -> None:
    """Barks outrank every other kind; `units.merge_classes` then gives them their
    place in the dialogue tree while keeping the bark category."""
    for uid in barks:
        classes[uid] = {"cat": "bark", "group": "", "role": "", "order": 0}
