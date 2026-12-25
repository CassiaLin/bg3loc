"""Human mode: CSV material out, filled CSV in, same rebuild as the AI mode."""
from __future__ import annotations

import csv
import zipfile
from pathlib import Path

import pytest

from test_ai_pipeline_e2e import fake_backend, game  # noqa: F401  (fixtures)

FIREBALL = "h00000001g0000g0000g0000g000000000001"


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _fill(root: Path, translations: dict[str, str]) -> None:
    for path in (root / "csv").glob("*.csv"):
        rows = _rows(path)
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            for r in rows:
                r["譯文"] = translations.get(r["英文原文"], "")
                w.writerow(r)


def _pak_text(pak: Path) -> str:
    with zipfile.ZipFile(pak) as z:
        return z.read(next(n for n in z.namelist() if n.endswith(".loca"))).decode("utf-8")


@pytest.fixture
def workspace(tmp_path, game, fake_backend):
    from bg3loc.human import extract
    out = tmp_path / "work" / "human"
    meta = extract(game, out, dialogue="off", speakers="off", log=lambda m: None)
    assert meta["rows"] == 4 and meta["skipped"] == 1
    return out


def test_extract_writes_csv_with_official_translation_and_guide(workspace):
    rows = [r for p in sorted((workspace / "csv").glob("*.csv")) for r in _rows(p)]
    by_en = {r["英文原文"]: r for r in rows}
    assert by_en["Fireball"]["官方繁中"] == "火球" and by_en["Fireball"]["類別"] == "法術與動作"
    assert by_en["Fireball"]["分組"] == "Projectile_Fireball" and by_en["Fireball"]["譯文"] == ""
    assert by_en["A line only English has."]["官方繁中"] == ""
    assert len({r["編號"] for r in rows}) == 4
    assert (workspace / "說明.md").is_file()


def test_build_uses_filled_rows_and_keeps_official_text_for_blank_ones(workspace):
    from bg3loc.human import build, check
    _fill(workspace, {"Fireball": "火球術", "A line only English has.": "只有英文的一句。"})
    result = check(workspace)
    assert result["status"] == "ok" and result["translated"] == 2 and result["errors"] == 0
    built = build(workspace, log=lambda m: None)
    text = _pak_text(next(Path(a["path"]) for a in built["artifacts"] if a["type"] == "pak"))
    assert "火球術" in text and "只有英文的一句。" in text
    assert "你好，朋友。" in text and "敏捷豁免" in text  # blank rows keep the official text
    assert built["translatedRows"] == 2 and built["newTargetNodes"] == 1


def test_markup_errors_block_the_build_unless_skipped_and_style_only_warns(workspace):
    from bg3loc.ai.workspace import WorkspaceError
    from bg3loc.human import build, check
    saving_throw = next(r["英文原文"] for p in (workspace / "csv").glob("*.csv") for r in _rows(p) if "LSTag" in r["英文原文"])
    _fill(workspace, {saving_throw: "進行敏捷豁免，否則受到 [1]。", "Fireball": "火球術,好"})
    result = check(workspace)
    assert result["status"] == "fix" and result["errors"] >= 1 and result["warnings"] == 1 and result["valid"] == 1
    report = _rows(workspace / "檢查報告.csv")
    assert {r["嚴重度"] for r in report} == {"錯誤", "提醒"}
    with pytest.raises(WorkspaceError) as exc:
        build(workspace, log=lambda m: None)
    assert exc.value.code == "TRANSLATION_INVALID"
    built = build(workspace, skip_invalid=True, log=lambda m: None)
    text = _pak_text(next(Path(a["path"]) for a in built["artifacts"] if a["type"] == "pak"))
    assert built["skippedInvalidRows"] == 1 and "火球術,好" in text and "敏捷豁免</LSTag>" in text.replace("&lt;", "<").replace("&gt;", ">")


def test_rows_can_be_reordered_and_other_columns_dropped(workspace):
    from bg3loc.human import check
    path = next(p for p in (workspace / "csv").glob("*.csv") if any(r["英文原文"] == "Fireball" for r in _rows(p)))
    rows = _rows(path)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["譯文", "編號"])
        for r in reversed(rows):
            w.writerow(["火球術" if r["英文原文"] == "Fireball" else "", r["編號"]])
    assert check(workspace)["valid"] == 1


def test_non_utf8_csv_and_unknown_ids_are_reported(workspace):
    from bg3loc.ai.workspace import WorkspaceError
    from bg3loc.human import check
    path = sorted((workspace / "csv").glob("*.csv"))[0]
    rows = _rows(path)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["編號", "譯文"])
        w.writerow(["nope-000001", "測試"])
    result = check(workspace)
    assert result["errors"] == 1 and result["valid"] == 0
    with path.open("w", encoding="cp950", newline="") as f:
        csv.writer(f).writerows([["編號", "譯文"], [rows[0]["編號"], "測試"]])
    with pytest.raises(WorkspaceError) as exc:
        check(workspace)
    assert exc.value.code == "CSV_NOT_UTF8"


def test_ai_and_human_workspaces_are_not_interchangeable(workspace):
    from bg3loc.ai.workspace import Workspace, WorkspaceError
    with pytest.raises(WorkspaceError) as exc:
        Workspace(workspace).meta()
    assert exc.value.code == "NOT_A_WORKSPACE"


def test_install_mod_uses_only_valid_filled_rows(workspace, fake_backend, tmp_path):
    from bg3loc.ai.modpak import install_human, uninstall_human
    from bg3loc.ai.workspace import WorkspaceError
    _fill(workspace, {"Fireball": "火球術", "Hello there, friend.": "嗨 [9]"})
    mods = tmp_path / "Mods"
    with pytest.raises(WorkspaceError) as exc:
        install_human(workspace, mods, backend=fake_backend, log=lambda m: None)
    assert exc.value.code == "TRANSLATION_INVALID" and not mods.exists()
    result = install_human(workspace, mods, skip_invalid=True, backend=fake_backend, log=lambda m: None)
    text = _pak_text(Path(result["installed"]))
    assert result["lines"] == 1 and "火球術" in text and "嗨" not in text and "你好" not in text
    assert uninstall_human(workspace)["status"] == "UNINSTALLED" and not list(mods.iterdir())
