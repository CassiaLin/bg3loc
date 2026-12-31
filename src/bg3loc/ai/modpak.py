"""Mod PAK containing only a workspace's translations, and installing it.

Unlike a full rebuilt language PAK (which still carries every untouched
official line), the mod PAK holds just the accepted translations:

    Localization/<Target>/<folder>.loca    only our ContentUids
    Mods/<Folder>/meta.lsx                  module identity

Placing it in the user's Mods folder is enough: tested in game (2026-11-12),
the game loads its language file and overrides the official lines without the
mod being enabled in the mod manager. Installing therefore only copies one
file into %LOCALAPPDATA%; Steam's game files and modsettings.lsx are never
touched, and uninstalling deletes that file.

Shared by the AI mode (`ai mod`, `ai install-mod`) and the human mode
(`human mod`, `human install-mod`). Each workspace keeps its own module
identity and install record in its metadata file.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import uuid
from pathlib import Path
from typing import Any, Callable, Iterable
from xml.sax.saxutils import quoteattr

from bg3loc.ai.workspace import Workspace, WorkspaceError, _iso, _now, _read_jsonl, _write_json

FOLDER_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{2,63}$")
DEFAULT_FOLDER = "BG3LocRetranslation"
DEFAULT_NAME = "BG3 Traditional Chinese Retranslation"
Log = Callable[[str], None]


def version64(major: int, minor: int, revision: int, build: int) -> int:
    """Larian's packed module version: 1.0.0.N -> int64."""
    return (major << 55) | (minor << 47) | (revision << 31) | build


def meta_lsx(*, name: str, folder: str, module_uuid: str, author: str, description: str, version: int) -> str:
    def attr(id_: str, type_: str, value: Any) -> str:
        return f'                    <attribute id="{id_}" type="{type_}" value={quoteattr(str(value))}/>\n'

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<save>\n"
        '    <version major="4" minor="0" revision="9" build="331"/>\n'
        '    <region id="Config">\n'
        '        <node id="root">\n'
        "            <children>\n"
        '                <node id="Dependencies"/>\n'
        '                <node id="ModuleInfo">\n'
        + attr("Author", "LSString", author)
        + attr("Description", "LSString", description)
        + attr("Folder", "LSString", folder)
        + attr("MD5", "LSString", "")
        + attr("Name", "FixedString", name)
        + attr("NumPlayers", "uint8", 4)
        + attr("Tags", "LSString", "")
        + attr("Type", "FixedString", "Add-on")
        + attr("UUID", "FixedString", module_uuid)
        + attr("Version64", "int64", version)
        + attr("TargetModes", "LSString", "Story")
        + "                </node>\n"
        "            </children>\n"
        "        </node>\n"
        "    </region>\n"
        "</save>\n"
    )


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- workspace adapters

class _MetaStore:
    """Read/modify/write of the `mod` and `modInstall` entries of a workspace's
    metadata file (workspace.json for AI, human.json for human mode)."""

    def __init__(self, load: Callable[[], dict], save: Callable[[dict], None], lock=None) -> None:
        self.load, self.save, self._lock = load, save, lock

    def update(self, fn: Callable[[dict], Any]) -> Any:
        if self._lock is None:
            meta = self.load(); out = fn(meta); self.save(meta); return out
        with self._lock():
            meta = self.load(); out = fn(meta); self.save(meta); return out


def _ai_store(ws: Workspace) -> _MetaStore:
    return _MetaStore(ws.meta, lambda m: _write_json(ws.meta_path, m), ws.lock)


def _human_store(root: Path) -> _MetaStore:
    from bg3loc import human
    path = human._internal(root) / "human.json"
    return _MetaStore(lambda: human.load_meta(root),
                      lambda m: path.write_text(json.dumps(m, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"))


def next_identity(store: _MetaStore, name: str | None, folder: str | None) -> dict[str, Any]:
    """Stable per-workspace module identity; the build counter grows each run
    (a failed run gives its number back, see release_build)."""
    def step(meta: dict) -> dict:
        mod = dict(meta.get("mod") or {})
        if not mod:
            mod = {"uuid": str(uuid.uuid4()), "folder": folder or DEFAULT_FOLDER, "name": name or DEFAULT_NAME, "build": 0}
        if folder:
            mod["folder"] = folder
        if name:
            mod["name"] = name
        if not FOLDER_RE.match(mod["folder"]):
            raise WorkspaceError("MOD_FOLDER_INVALID", "模組資料夾名稱只能用英數字與底線，3–64 字，以英文字母開頭")
        mod["build"] = int(mod.get("build", 0)) + 1
        meta["mod"] = mod
        return mod
    return store.update(step)


def versioned(meta: dict[str, Any], texts: dict[str, str]) -> list[tuple[str, int, str]]:
    """(ContentUid, version, text), using the target version when the official
    file has the line, else the source version."""
    build_manifest = Path(meta["buildManifest"])
    material = _read_jsonl(next((build_manifest.parent / "materials" / "basic").glob("*.jsonl")))
    by_uid = {r["ContentUid"]: r for r in material}
    out = []
    for uid, text in sorted(texts.items()):
        row = by_uid[uid]
        version = row.get("TargetVersion") if row.get("TargetVersion") is not None else row.get("SourceVersion")
        out.append((uid, int(version or 1), text))
    return out


def collect_records(ws: Workspace) -> list[tuple[str, int, str]]:
    return versioned(ws.meta(), {uid: t["text"] for uid, t in ws.translations().items()})


# ---------------------------------------------------------------- build

def _backend(backend):
    if backend is not None:
        return backend
    from bg3loc.backends import backend_from_probe, resolve_backend
    backend = backend_from_probe(resolve_backend())
    if backend is None:
        raise WorkspaceError("BACKEND_UNAVAILABLE", "找不到 Divine/LSLib，請設定 BG3LOC_DIVINE_EXE")
    return backend


def package(records: Iterable[tuple[str, int, str]], mod: dict[str, Any], target: str, work: Path, dest: Path, *,
            author: str = "BG3Loc", log: Log = print, backend=None) -> dict[str, Any]:
    """Write the LOCA and meta.lsx, pack them and verify the result."""
    from bg3loc.rebuilder import LocaRecord, parse_loca_xml, write_loca_xml

    records = list(records)
    if not records:
        raise WorkspaceError("NOTHING_TO_BUILD", "還沒有任何已完成的譯文")
    backend = _backend(backend)
    stage = work / "stage"
    loca_rel = f"Localization/{target}/{mod['folder'].lower()}.loca"
    meta_rel = f"Mods/{mod['folder']}/meta.lsx"
    xml = work / "mod.xml"
    work.mkdir(parents=True, exist_ok=True)
    write_loca_xml(xml, [LocaRecord(u, v, t) for u, v, t in records])
    loca = stage.joinpath(*loca_rel.split("/"))
    loca.parent.mkdir(parents=True, exist_ok=True)
    log(f"轉換 {len(records)} 句為 LOCA……")
    backend.convert_loca(xml, loca)
    roundtrip = work / "roundtrip.xml"
    backend.convert_loca(loca, roundtrip)
    if {r.content_uid: r.text for r in parse_loca_xml(roundtrip)} != {u: t for u, _, t in records}:
        raise WorkspaceError("MOD_LOCA_ROUNDTRIP_FAILED", "LOCA 轉換後內容不一致")
    meta_path = stage.joinpath(*meta_rel.split("/"))
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(meta_lsx(name=mod["name"], folder=mod["folder"], module_uuid=mod["uuid"], author=author,
                                  description=f"{target} retranslation ({len(records)} lines)",
                                  version=version64(1, 0, 0, mod["build"])), encoding="utf-8")
    dest.mkdir(parents=True, exist_ok=False)
    pak = dest / f"{mod['folder']}.pak"
    log("打包模組……")
    backend.create_package(stage, pak)
    listed = {e.path.replace("\\", "/").casefold() for e in backend.list_archive(pak)}
    if listed != {loca_rel.casefold(), meta_rel.casefold()}:
        raise WorkspaceError("MOD_PACKAGE_INVALID", f"模組 PAK 內容不符預期：{sorted(listed)}")
    shutil.rmtree(stage, ignore_errors=True)
    result = {
        "status": "BUILT",
        "pak": str(pak),
        "sha256": _sha256(pak),
        "lines": len(records),
        "module": {"name": mod["name"], "folder": mod["folder"], "uuid": mod["uuid"], "version": f"1.0.0.{mod['build']}"},
        "note": "只含本工作區的譯文，不含未修改的官方文字",
    }
    (dest / "build-result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (dest / "安裝說明.txt").write_text(
        f"自動安裝：執行 install-mod 指令。\n手動安裝：把 {pak.name} 放到 %LOCALAPPDATA%\\Larian Studios\\Baldur's Gate 3\\Mods\\，"
        "重開遊戲即生效（不需要在模組管理器啟用）。\n移除：刪除該 PAK。\n本模組只含重譯的句子，不修改遊戲原始檔案。\n",
        encoding="utf-8")
    return result


def _build(store: _MetaStore, records, target: str, internal: Path, root: Path, output: Path | None, *,
           name, folder, author, log, backend) -> dict[str, Any]:
    records = list(records)
    if not records:
        raise WorkspaceError("NOTHING_TO_BUILD", "還沒有任何已完成的譯文")
    mod = next_identity(store, name, folder)
    stamp = f'{_now().strftime("%Y%m%dT%H%M%S")}-{mod["build"]}'  # build number keeps quick reruns apart
    dest = Path(output) if output else root / "output" / f"mod-{stamp}"
    try:
        return package(records, mod, target, internal / "mod" / stamp, dest, author=author, log=log, backend=backend)
    except BaseException:
        release_build(store, mod["build"])
        raise


def release_build(store: _MetaStore, build: int) -> None:
    """Give back a build number whose packaging failed, so the next successful
    build reuses it. Left alone if another build has taken a later number."""
    def step(meta: dict) -> None:
        mod = meta.get("mod")
        if mod and int(mod.get("build", 0)) == build:
            mod["build"] = build - 1
    store.update(step)


def build_mod(root: Path, output: Path | None = None, *, name: str | None = None, folder: str | None = None,
              author: str = "BG3Loc", log: Log = print, backend=None) -> dict[str, Any]:
    """AI workspace -> mod PAK."""
    from bg3loc.ai.pipeline import check_workspace_path
    check_workspace_path(root)
    ws = Workspace(root)
    return _build(_ai_store(ws), collect_records(ws), ws.meta()["target"], ws.internal, ws.root, output,
                  name=name, folder=folder, author=author, log=log, backend=backend)


def build_human_mod(root: Path, output: Path | None = None, *, skip_invalid: bool = False, name: str | None = None,
                    folder: str | None = None, author: str = "BG3Loc", log: Log = print, backend=None) -> dict[str, Any]:
    """Human workspace -> mod PAK, from the CSV rows that pass the check."""
    from bg3loc import human
    from bg3loc.ai.pipeline import check_workspace_path
    check_workspace_path(root)
    root = Path(root).resolve()
    meta = human.load_meta(root)
    texts = human.accepted_translations(root, skip_invalid=skip_invalid)
    return _build(_human_store(root), versioned(meta, texts), meta["target"], human._internal(root), root, output,
                  name=name, folder=folder, author=author, log=log, backend=backend)


# ---------------------------------------------------------------- install

def mods_dir(override: Path | None = None) -> Path:
    """The game's user Mods folder (Windows: %LOCALAPPDATA%; override for tests or
    other platforms with --mods-dir or BG3LOC_MODS_DIR)."""
    if override:
        return Path(override)
    if os.environ.get("BG3LOC_MODS_DIR"):
        return Path(os.environ["BG3LOC_MODS_DIR"])
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        raise WorkspaceError("MODS_DIR_UNKNOWN", "找不到遊戲的 Mods 資料夾；請用 --mods-dir 指定")
    return Path(local) / "Larian Studios" / "Baldur's Gate 3" / "Mods"


def install(store: _MetaStore, built: dict[str, Any], mods: Path | None = None) -> dict[str, Any]:
    """Copy the built PAK into the Mods folder (atomic replace) and record it."""
    target_dir = mods_dir(mods)
    target_dir.mkdir(parents=True, exist_ok=True)
    src = Path(built["pak"])
    dest = target_dir / src.name
    tmp = dest.with_name(dest.name + ".bg3loc-tmp")
    shutil.copyfile(src, tmp)
    if _sha256(tmp) != built["sha256"]:
        tmp.unlink(missing_ok=True)
        raise WorkspaceError("MOD_COPY_CHANGED", "複製到 Mods 資料夾後內容不符")
    os.replace(tmp, dest)
    record = {"path": str(dest), "sha256": built["sha256"], "lines": built["lines"],
              "version": built["module"]["version"], "at": _iso(_now())}
    store.update(lambda meta: meta.__setitem__("modInstall", record))
    return {
        "status": "INSTALLED",
        "installed": str(dest),
        "lines": built["lines"],
        "version": built["module"]["version"],
        "message": "重開遊戲即生效，不需要在模組管理器啟用。遊戲檔案沒有被修改。",
        "uninstall": "執行 uninstall-mod 指令，或刪除該 PAK",
    }


def uninstall(store: _MetaStore, force: bool = False) -> dict[str, Any]:
    """Delete the installed PAK this workspace recorded, if it is still ours."""
    record = store.load().get("modInstall")
    if not record:
        raise WorkspaceError("MOD_NOT_INSTALLED", "這個工作區沒有安裝過模組")
    path = Path(record["path"])
    if path.is_file():
        if _sha256(path) != record["sha256"] and not force:
            raise WorkspaceError("MOD_FILE_CHANGED",
                                 f"{path} 已不是本工作區安裝的版本（可能被其他工作區或手動更新）；"
                                 "確定要刪除請加 --force")
        path.unlink()
        status = "UNINSTALLED"
    else:
        status = "ALREADY_REMOVED"
    store.update(lambda meta: meta.pop("modInstall", None))
    return {"status": status, "removed": str(path), "message": "重開遊戲後恢復官方譯文"}


def install_ai(root: Path, mods: Path | None = None, *, name=None, folder=None, author="BG3Loc",
               log: Log = print, backend=None) -> dict[str, Any]:
    built = build_mod(root, name=name, folder=folder, author=author, log=log, backend=backend)
    return install(_ai_store(Workspace(root)), built, mods)


def install_human(root: Path, mods: Path | None = None, *, skip_invalid=False, name=None, folder=None,
                  author="BG3Loc", log: Log = print, backend=None) -> dict[str, Any]:
    built = build_human_mod(root, skip_invalid=skip_invalid, name=name, folder=folder, author=author,
                            log=log, backend=backend)
    return install(_human_store(Path(root).resolve()), built, mods)


def uninstall_ai(root: Path, force: bool = False) -> dict[str, Any]:
    return uninstall(_ai_store(Workspace(root)), force)


def uninstall_human(root: Path, force: bool = False) -> dict[str, Any]:
    return uninstall(_human_store(Path(root).resolve()), force)
