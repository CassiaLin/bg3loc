"""End-to-end `bg3loc ai` pipeline on a synthetic game, through the real
scan -> extract -> workspace -> next/submit -> build -> mod code paths.

Only the archive backend is replaced: PAKs are zip files and LOCA files hold
their XML directly, so no game data and no Divine/LSLib are needed.
"""
from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest

from bg3loc.backends import ArchiveEntry, BackendProbe

EN = [
    ("h00000001g0000g0000g0000g000000000001", 1, "Fireball"),
    ("h002", 1, 'Make a <LSTag Tooltip="DexteritySavingThrow">Dexterity Saving Throw</LSTag> or take [1].'),
    ("h003", 2, "Hello there, friend."),
    ("h004", 1, "DisagreeClosed&lt;br&gt;var 3"),
    ("h005", 1, "A line only English has."),
]
ZH = [
    ("h00000001g0000g0000g0000g000000000001", 1, "火球"),
    ("h002", 1, '進行<LSTag Tooltip="DexteritySavingThrow">敏捷豁免</LSTag>，否則受到 [1]。'),
    ("h003", 2, "你好，朋友。"),
    ("h004", 1, "DisagreeClosed&lt;br&gt;var 3"),
]


def _loca(rows) -> bytes:
    body = "".join(f'<content contentuid="{u}" version="{v}">{t.replace("<", "&lt;").replace(">", "&gt;") if "LSTag" in t else t}</content>'
                   for u, v, t in rows)
    return f'<?xml version="1.0" encoding="utf-8"?><contentList>{body}</contentList>'.encode("utf-8")


def _pak(path: Path, files: dict[str, bytes]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)


class ZipBackend:
    """PAK = zip; LOCA = its XML; conversions are byte copies."""

    id = "fake-zip"

    def list_archive(self, package, expression="*"):
        with zipfile.ZipFile(package) as z:
            return [ArchiveEntry(path=i.filename, size=i.file_size, crc=i.CRC) for i in z.infolist()]

    def extract_single_file(self, package, packaged_path, destination):
        Path(destination).parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(package) as z:
            name = next(n for n in z.namelist() if n.replace("\\", "/").casefold() == packaged_path.replace("\\", "/").casefold())
            Path(destination).write_bytes(z.read(name))

    def extract_package(self, package, destination):
        with zipfile.ZipFile(package) as z:
            z.extractall(destination)

    def create_package(self, source_dir, destination):
        with zipfile.ZipFile(destination, "w") as z:
            for p in sorted(Path(source_dir).rglob("*")):
                if p.is_file():
                    z.write(p, p.relative_to(source_dir).as_posix())

    def convert_loca(self, source, destination):
        Path(destination).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)

    def convert_resource(self, source, destination):  # pragma: no cover - research/dialogue are off
        raise NotImplementedError


@pytest.fixture
def game(tmp_path):
    root = tmp_path / "Baldurs Gate 3"
    loc = root / "Data" / "Localization"
    _pak(loc / "English.pak", {"Localization/English/english.loca": _loca(EN)})
    _pak(loc / "ChineseTraditional" / "ChineseTraditional.pak",
         {"Localization/ChineseTraditional/chinesetraditional.loca": _loca(ZH)})
    _pak(root / "Data" / "Shared.pak", {"Public/Shared/Stats/Generated/Data/Spell.txt":
                                         b'new entry "Projectile_Fireball"\ntype "SpellData"\ndata "DisplayName" "h00000001g0000g0000g0000g000000000001;1"\n'})
    return root


@pytest.fixture
def fake_backend():
    backend = ZipBackend()
    probe = BackendProbe(id="fake-zip", available=True, version="1")
    with patch("bg3loc.scanner.resolve_backend", return_value=probe), \
            patch("bg3loc.scanner.backend_from_probe", return_value=backend), \
            patch("bg3loc.backends.resolve_backend", return_value=probe), \
            patch("bg3loc.backends.backend_from_probe", return_value=backend), \
            patch("bg3loc.extractor.backend_from_manifest", return_value=backend), \
            patch("bg3loc.rebuilder.backend_from_manifest", return_value=backend):
        yield backend


def _zip_text(pak: Path, suffix: str) -> str:
    with zipfile.ZipFile(pak) as z:
        name = next(n for n in z.namelist() if n.endswith(suffix))
        return z.read(name).decode("utf-8")


def test_extract_translate_build_and_mod(tmp_path, game, fake_backend):
    from bg3loc.ai.modpak import build_mod
    from bg3loc.ai.pipeline import build, extract
    from bg3loc.ai.workspace import Workspace

    out = tmp_path / "work" / "translation"
    meta = extract(game, out, research="off", dialogue="off", speakers="off", log=lambda m: None)
    assert meta["skipped"] == 1  # voice label
    ws = Workspace(out)
    assert (out / "AGENTS.md").is_file() and ws.status()["rows"] == 4

    # An agent works through every batch.
    translations = {"Fireball": "火球術", "Hello there, friend.": "嗨，朋友。", "A line only English has.": "只有英文的一句。"}
    while True:
        r = ws.next("codex")
        if r["status"] != "ok":
            break
        rows = [json.loads(x) for x in Path(r["task"]).read_text(encoding="utf-8").splitlines()[1:]]
        ret = []
        for row in rows:
            zh = translations.get(row["en"]) or "進行<t1>敏捷豁免檢定</t1>，否則受到 [1]。"
            ret.append({"id": row["id"], "zh": zh})
        p = Path(r["return"])
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in ret) + "\n", encoding="utf-8")
        res = ws.submit(p, "codex")
        assert res["status"] == "ok", res
    assert r["status"] == "done" and ws.status()["done"] == 4

    built = build(out, log=lambda m: None)
    pak = next(Path(a["path"]) for a in built["artifacts"] if a["type"] == "pak")
    text = _zip_text(pak, "chinesetraditional.loca")
    assert "火球術" in text and "嗨，朋友。" in text and "只有英文的一句。" in text
    assert "敏捷豁免檢定" in text and 'Tooltip="DexteritySavingThrow"' in text.replace("&quot;", '"')
    assert "DisagreeClosed" in text  # skipped line keeps the official text
    assert built["newTargetNodes"] == 1  # h005 had no official translation

    mod = build_mod(out, backend=fake_backend, log=lambda m: None)
    mod_text = _zip_text(Path(mod["pak"]), ".loca")
    assert mod["lines"] == 4 and "DisagreeClosed" not in mod_text and "火球術" in mod_text


def test_build_refuses_when_game_language_file_changed(tmp_path, game, fake_backend):
    from bg3loc.ai.pipeline import build, extract
    from bg3loc.ai.workspace import Workspace, WorkspaceError

    out = tmp_path / "work" / "translation"
    extract(game, out, research="off", dialogue="off", speakers="off", log=lambda m: None)
    ws = Workspace(out)
    r = ws.next("codex")
    rows = [json.loads(x) for x in Path(r["task"]).read_text(encoding="utf-8").splitlines()[1:]]
    p = Path(r["return"])
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"id": rows[0]["id"], "zh": "火球術"}, ensure_ascii=False) + "\n", encoding="utf-8")
    ws.submit(p, "codex")
    _pak(game / "Data" / "Localization" / "ChineseTraditional" / "ChineseTraditional.pak",
         {"Localization/ChineseTraditional/chinesetraditional.loca": _loca(ZH[:2])})
    with pytest.raises(WorkspaceError) as exc:
        build(out, log=lambda m: None)
    assert exc.value.code == "SOURCE_CHANGED"


def test_extract_classifies_from_game_data_without_research_tools(tmp_path, game, fake_backend):
    from bg3loc.ai.pipeline import extract
    from bg3loc.ai.workspace import Workspace

    out = tmp_path / "work" / "translation"
    meta = extract(game, out, dialogue="off", speakers="off", log=lambda m: None)
    assert meta["classification"] == "auto" and meta["classifiedUids"] == 1
    spell = [b for b in Workspace(out).meta()["batches"] if b["cat"] == "spell"]
    assert len(spell) == 1 and spell[0]["rows"] == 1


def _translate_all(out, translations):
    from bg3loc.ai.workspace import Workspace
    ws = Workspace(out)
    while (r := ws.next("codex"))["status"] == "ok":
        rows = [json.loads(x) for x in Path(r["task"]).read_text(encoding="utf-8").splitlines()[1:]]
        p = Path(r["return"])
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("".join(json.dumps({"id": x["id"], "zh": translations.get(x["en"], "進行<t1>敏捷豁免檢定</t1>，否則受到 [1]。")},
                                        ensure_ascii=False) + "\n" for x in rows), encoding="utf-8")
        assert ws.submit(p, "codex")["status"] == "ok"  # a rejected row would loop forever


def test_install_mod_copies_into_mods_folder_and_uninstall_removes_it(tmp_path, game, fake_backend):
    from bg3loc.ai.modpak import install_ai, uninstall_ai
    from bg3loc.ai.pipeline import extract
    from bg3loc.ai.workspace import Workspace, WorkspaceError

    out = tmp_path / "work" / "translation"
    extract(game, out, research="off", dialogue="off", speakers="off", log=lambda m: None)
    _translate_all(out, {"Fireball": "火球術", "Hello there, friend.": "嗨，朋友。", "A line only English has.": "只有英文的一句。"})
    mods = tmp_path / "LocalAppData" / "Mods"
    first = install_ai(out, mods, backend=fake_backend, log=lambda m: None)
    pak = Path(first["installed"])
    assert first["status"] == "INSTALLED" and pak.parent == mods and pak.name == "BG3LocRetranslation.pak"
    assert "火球術" in _zip_text(pak, ".loca")
    assert Workspace(out).meta()["modInstall"]["path"] == str(pak)

    second = install_ai(out, mods, backend=fake_backend, log=lambda m: None)  # reinstall replaces in place
    assert second["version"] == "1.0.0.2" and sorted(p.name for p in mods.iterdir()) == ["BG3LocRetranslation.pak"]

    pak.write_bytes(b"someone else's file")
    with pytest.raises(WorkspaceError) as exc:
        uninstall_ai(out)
    assert exc.value.code == "MOD_FILE_CHANGED" and pak.exists()
    assert uninstall_ai(out, force=True)["status"] == "UNINSTALLED" and not pak.exists()
    with pytest.raises(WorkspaceError) as exc:
        uninstall_ai(out)
    assert exc.value.code == "MOD_NOT_INSTALLED"
