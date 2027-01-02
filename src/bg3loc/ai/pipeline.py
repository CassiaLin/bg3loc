"""Extract a workspace from the game and rebuild language files from it.

Reuses the existing, tested scan/extract/build/validate/rebuild stages; this
module only wires them together and adds the AI-facing workspace.
"""
from __future__ import annotations

import csv
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any, Callable

from bg3loc.ai.units import build_units, classify_dialogues, classify_mappings, merge_classes
from bg3loc.ai.workspace import DEFAULT_BUDGET, Workspace, WorkspaceError, _now, _read_jsonl

Log = Callable[[str], None]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def check_workspace_path(root: Path) -> None:
    """LSLib's packager silently skips files under dot-prefixed folders, which
    yields an empty PAK at rebuild time; refuse such locations up front."""
    hidden = [p for p in Path(root).resolve().parts[1:] if p.startswith(".")]
    if hidden:
        raise WorkspaceError("WORKSPACE_PATH_UNSUPPORTED",
                             f"工作區路徑不能包含以「.」開頭的資料夾（{hidden[0]}），"
                             "LSLib 打包時會略過其中的檔案；請換一個位置")


def load_glossary(path: Path) -> dict[str, str]:
    """Accept JSONL ({english, zh_tw} or {en, zh}), JSON {en: zh}, or CSV (en, zh)."""
    text = path.read_text(encoding="utf-8-sig")
    out: dict[str, str] = {}
    if path.suffix.casefold() == ".csv":
        for row in csv.reader(text.splitlines()):
            if len(row) >= 2 and row[0].strip() and row[1].strip() and row[0].strip().casefold() not in {"english", "en", "英文"}:
                out[row[0].strip()] = row[1].strip()
        return out
    if path.suffix.casefold() == ".json":
        data = json.loads(text)
        return {str(k): str(v) for k, v in data.items()}
    for line in text.splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        en = rec.get("english") or rec.get("en")
        zh = rec.get("zh_tw") or rec.get("zh")
        if en and zh and rec.get("status", "") != "DISPUTED":
            out[str(en)] = str(zh)
    return out


def extract(
    game_dir: Path | None,
    output: Path,
    *,
    source: str = "English",
    target: str = "ChineseTraditional",
    budget: int = DEFAULT_BUDGET,
    research: str = "auto",
    dialogue: str = "auto",
    speakers: str = "auto",
    style: Path | None = None,
    glossary: Path | None = None,
    carry_from: Path | None = None,
    log: Log = print,
) -> dict[str, Any]:
    check_workspace_path(output)
    ws = Workspace(output)
    if ws.root.exists() and any(ws.root.iterdir()):
        raise WorkspaceError("OUTPUT_EXISTS", f"{ws.root} 已存在且不是空資料夾，請指定新的位置")
    unitset, extra, _aligned = prepare(game_dir, ws.internal / "work", source=source, target=target,
                                       research=research, dialogue=dialogue, speakers=speakers, log=log)
    meta = ws.create(
        unitset,
        source=source,
        target=target,
        budget=budget,
        style=style.read_text(encoding="utf-8-sig") if style else "",
        glossary=load_glossary(glossary) if glossary else None,
        extra=extra,
    )
    log(f"完成：{meta['units']} 列（涵蓋 {meta['uids']} 句），{len(meta['batches'])} 批，略過 {meta['skipped']} 句內部字串")
    if carry_from is not None:
        carried = ws.carry_over(carry_from)
        log(f"沿用舊版譯文：{carried['sameUid'] + carried['sameText']} 列；英文有變動 {carried['changed']} 列、"
            f"新增 {carried['new']} 列待翻譯；舊版有 {carried['removed']} 句已不在遊戲中")
        meta = {**meta, "carried": carried}
    return meta


def prepare(
    game_dir: Path | None,
    work: Path,
    *,
    source: str = "English",
    target: str = "ChineseTraditional",
    research: str = "auto",
    dialogue: str = "auto",
    speakers: str = "auto",
    log: Log = print,
):
    """Everything before translation, shared by the AI and human modes: scan,
    extract, classify, order dialogue and name speakers. Returns the translation
    units, the workspace metadata and the aligned source/target rows."""
    from bg3loc.builder import BuildRequest, run_build
    from bg3loc.extractor import ExtractRequest, run_extract
    from bg3loc.io import write_json
    from bg3loc.scanner import ScanRequest, build_manifest

    work.mkdir(parents=True)

    log("掃描遊戲安裝……")
    scan = build_manifest(ScanRequest(game_dir=game_dir))
    scan_path = work / "scan-manifest.json"
    write_json(scan_path, scan)
    log(f"提取 {source} 與 {target} 語言檔……")
    extract_manifest = run_extract(ExtractRequest(scan_manifest=scan_path, source=source, target=target,
                                                  output=work / "extract"))
    extract_path = work / "extract" / "extract-manifest.json"
    run_build(BuildRequest(extract_manifest=extract_path, mode="basic", format="jsonl",
                           max_rows=10**9, output=work / "build"))

    classes: dict[str, dict[str, Any]] = {}
    research_used = "off"
    if research == "auto":
        log("讀取遊戲資料以分類（法術、被動、狀態、任務、介面、創角外觀）……")
        try:
            classes = _game_classes(Path(scan["game"]["installPath"]))
            research_used = "auto"
        except Exception as exc:  # classification is an optimisation, never a blocker
            log(f"分類失敗，改用簡易分類：{exc}")
    elif research not in {"off", ""}:
        classes = classify_mappings(_read_jsonl(Path(research)))
        research_used = str(research)

    game_root = Path(scan["game"]["installPath"])
    dialogue_used, speakers_used, named = "off", "off", 0
    ddir: Path | None = None
    if dialogue == "auto":
        log("匯出對話樹以依劇情順序排列對話（約 1.8 萬個檔案，需要幾分鐘）……")
        try:
            ddir = work / "dialogue"
            _export_dialogues(game_root, ddir)
            dialogue_used = "auto"
        except Exception as exc:
            log(f"對話樹匯出失敗，對話改用未分類排序：{exc}")
            ddir = None
    elif dialogue not in {"off", ""}:
        ddir = Path(dialogue)
        dialogue_used = str(dialogue)
    if ddir is not None:
        names: dict[str, str] = {}
        player: set[str] = set()
        if speakers not in {"off", ""}:
            try:
                if speakers == "auto":
                    log("解析角色資料以取得說話者名稱……")
                    names = _speaker_names(game_root, extract_manifest, extract_path, work / "speakers")
                    speakers_used = "auto"
                else:
                    names = json.loads(Path(speakers).read_text(encoding="utf-8"))
                    speakers_used = str(speakers)
                from bg3loc.ai.speakers import detect_player
                player = detect_player(_dialogue_rows(ddir, ("node",)), names)
            except Exception as exc:
                log(f"說話者名稱解析失敗，改用角色編號：{exc}")
        if research_used == "auto":  # a mappings file already carries its barks
            from bg3loc.ai.classify import bark_uids, mark_barks
            mark_barks(classes, bark_uids(_dialogue_rows(ddir, ("occurrence",))))
        dialogue_classes = classify_dialogues(_dialogue_rows(ddir), names, player)
        named = sum(1 for v in dialogue_classes.values() if v["sp"] and not v["sp"].startswith("角色"))
        classes = merge_classes(classes, dialogue_classes)

    aligned_path = Path(extract_manifest["aligned"])
    if not aligned_path.is_absolute():
        aligned_path = (extract_path.parent / aligned_path).resolve()
    aligned = _read_jsonl(aligned_path)
    unitset = build_units(aligned, source, target, classes)
    fingerprint = {
        str(Path(loc["packageFile"])): _sha256(Path(loc["packageFile"]))
        for loc in extract_manifest["locales"]
    }
    extra = {
        "game": scan["game"]["installPath"],
        "fingerprint": fingerprint,
        "extractManifest": str(extract_path),
        "buildManifest": str(work / "build" / "build-manifest.json"),
        "classification": research_used,
        "dialogue": dialogue_used,
        "speakers": speakers_used,
        "dialogueLinesWithNamedSpeaker": named,
        "classifiedUids": len(classes),
    }
    return unitset, extra, aligned


def _game_classes(game: Path) -> dict[str, dict[str, Any]]:
    from bg3loc.ai.classify import classify_game
    from bg3loc.backends import backend_from_probe, resolve_backend
    backend = backend_from_probe(resolve_backend())
    if backend is None:
        raise RuntimeError("Divine/LSLib backend unavailable")
    return classify_game(game, backend)


def items_review(root: Path, output: Path | None = None, mismatch_only: bool = False,
                 log: Log = print) -> dict[str, Any]:
    """List the workspace's item names next to their descriptions and book
    texts, read afresh from the game's item templates, level items and book
    tables (read-only)."""
    from bg3loc.ai.items import read_item_links
    from bg3loc.backends import backend_from_probe, resolve_backend
    ws = Workspace(root)
    backend = backend_from_probe(resolve_backend())
    if backend is None:
        raise WorkspaceError("BACKEND_UNAVAILABLE", "找不到 Divine.exe（LSLib），請設定 BG3LOC_DIVINE_EXE")
    log("讀取遊戲的物品資料……")
    links = read_item_links(Path(ws.meta()["game"]), backend, log)
    rows = ws.items_review(links, mismatch_only)
    dest = Path(output) if output else ws.root / "review" / "items.jsonl"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return {"status": "ok", "output": str(dest), "rows": len(rows),
            "withDescription": sum(1 for r in rows if any("desc" in it for it in r["items"])),
            "withBook": sum(1 for r in rows if any("book" in it for it in r["items"])),
            "titleMismatch": sum(1 for r in rows if r.get("titleMismatch")),
            "note": "每列是一個物品名和它的說明、書本內文；照說明判斷名稱的意思，"
                    "要修改時照 revise 格式寫 batch、id、zh"}


def appearance_review(root: Path, output: Path | None = None, log: Log = print) -> dict[str, Any]:
    """List the workspace's character-creation option names by slot, read
    afresh from the game's character-creation files (read-only)."""
    from bg3loc.ai.classify import classify_game
    from bg3loc.backends import backend_from_probe, resolve_backend
    ws = Workspace(root)
    backend = backend_from_probe(resolve_backend())
    if backend is None:
        raise WorkspaceError("BACKEND_UNAVAILABLE", "找不到 Divine.exe（LSLib），請設定 BG3LOC_DIVINE_EXE")
    log("讀取遊戲的創角資料……")
    classes = classify_game(Path(ws.meta()["game"]), backend, log, kinds={"appearance"})
    rows = ws.appearance_review({uid: c["group"] for uid, c in classes.items() if c["cat"] == "appearance"})
    dest = Path(output) if output else ws.root / "review" / "appearance.jsonl"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    slots: dict[str, int] = {}
    for r in rows:
        slots[r["slot"]] = slots.get(r["slot"], 0) + 1
    return {"status": "ok", "output": str(dest), "rows": len(rows), "slots": slots,
            "untranslated": sum(1 for r in rows if r["zh"] is None),
            "mixed": sum(1 for r in rows if r.get("mixed")),
            "note": "每列是一個選項名的現行譯文；要修改時照 revise 格式寫 batch、id、zh，"
                    "只改部分 uid 時用 uid 覆寫"}


def _export_dialogues(game: Path, out: Path) -> None:
    from bg3loc.backends import backend_from_probe, resolve_backend
    from bg3loc.research.dialogue_export import export_dialogue_research
    backend = backend_from_probe(resolve_backend())
    if backend is None:
        raise RuntimeError("Divine/LSLib backend unavailable")
    export_dialogue_research(game, backend, out)


def _speaker_names(game: Path, extract_manifest: dict[str, Any], extract_path: Path, out: Path) -> dict[str, str]:
    from bg3loc.ai.speakers import extract_speaker_table, resolve_names
    from bg3loc.backends import backend_from_probe, resolve_backend
    backend = backend_from_probe(resolve_backend())
    if backend is None:
        raise RuntimeError("Divine/LSLib backend unavailable")
    table = extract_speaker_table(game, backend)
    source = extract_manifest["sourceLocale"]
    normalized = Path(next(l for l in extract_manifest["locales"] if l["localeId"] == source)["normalized"])
    if not normalized.is_absolute():
        normalized = (extract_path.parent / normalized).resolve()
    english = {r["contentUid"]: r["text"] for r in _read_jsonl(normalized)}
    names = resolve_names(table, english)
    out.mkdir(parents=True, exist_ok=True)
    (out / "speaker-names.json").write_text(json.dumps(names, ensure_ascii=False, indent=0), encoding="utf-8")
    return names


def _dialogue_rows(folder: Path, families: tuple[str, ...] = ("node", "occurrence", "edge")):
    """Stream node, occurrence and edge records from a dialogue-audit export."""
    for family in families:
        path = folder / f"dialogue-{family}.jsonl"
        if not path.is_file():
            raise FileNotFoundError(path)
        with path.open(encoding="utf-8-sig") as f:
            for line in f:
                if line.strip():
                    yield json.loads(line)


def build(root: Path, output: Path | None = None, log: Log = print) -> dict[str, Any]:
    check_workspace_path(root)
    ws = Workspace(root)
    return rebuild(ws.meta(), ws.translations, ws.internal, ws.root, output, log)


def rebuild(meta: dict[str, Any], translations_of: Callable[[], dict[str, dict[str, Any]]], internal: Path,
            root: Path, output: Path | None = None, log: Log = print) -> dict[str, Any]:
    """Validate {uid: {text, by}} against the extraction and rebuild the language
    file. Shared by the AI and human modes."""
    from bg3loc.rebuilder import RebuildRequest, run_rebuild
    from bg3loc.validator import ValidateRequest, run_validate

    for path, expected in meta["fingerprint"].items():
        p = Path(path)
        if not p.is_file() or _sha256(p) != expected:
            raise WorkspaceError("SOURCE_CHANGED",
                                 f"遊戲語言檔已變更（{p.name}），可能是遊戲更新或已安裝其他版本；"
                                 "請還原官方檔案或重新 extract 後再 build")
    translations = translations_of()
    if not translations:
        raise WorkspaceError("NOTHING_TO_BUILD", "還沒有任何已完成的譯文")
    stamp = _now().strftime("%Y%m%dT%H%M%S")
    run_dir = internal / "runs" / stamp
    build_manifest = Path(meta["buildManifest"])
    material = _read_jsonl(next((build_manifest.parent / "materials" / "basic").glob("*.jsonl")))
    by_uid = {r["ContentUid"]: r for r in material}
    returns = []
    for uid, t in translations.items():
        row = dict(by_uid[uid])
        row["TranslatedTargetText"] = t["text"]
        row["TranslationStatus"] = "translated"
        row["TranslatorName"] = t["by"]
        returns.append(row)
    ret_path = run_dir / "returns.jsonl"
    ret_path.parent.mkdir(parents=True)
    with ret_path.open("w", encoding="utf-8", newline="\n") as f:
        for r in returns:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    log(f"驗證 {len(returns)} 句……")
    run_validate(ValidateRequest(build_manifest=build_manifest, input_spec=str(ret_path), strict=True,
                                 output=run_dir / "validate"))
    log("重建語言檔……")
    rebuilt = run_rebuild(RebuildRequest(validate_manifest=run_dir / "validate" / "validate-manifest.json",
                                         extract_manifest=Path(meta["extractManifest"]),
                                         output=run_dir / "rebuild"))
    dest = Path(output) if output else root / "output" / stamp
    dest.mkdir(parents=True, exist_ok=False)
    artifacts = []
    for a in rebuilt["artifacts"]:
        src = Path(a["path"])
        shutil.copyfile(src, dest / src.name)
        if _sha256(dest / src.name) != a["sha256"]:
            raise WorkspaceError("OUTPUT_COPY_CHANGED", f"{src.name} 複製後內容不符")
        artifacts.append({"type": a["type"], "path": str(dest / src.name), "sha256": a["sha256"]})
    result = {
        "status": "BUILT",
        "changedUids": rebuilt["merge"]["changedUidCount"],
        "newTargetNodes": rebuilt["merge"]["newTargetNodeCount"],
        "artifacts": artifacts,
        "output": str(dest),
        "note": "遊戲檔案沒有被修改。把 .pak 放進遊戲前請先備份原檔。",
    }
    (dest / "build-result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return result
