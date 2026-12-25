"""Human mode: CSV translation material for people, then check and rebuild.

Shares everything before translation with the AI mode (`ai.pipeline.prepare`)
and the rebuild after it (`ai.pipeline.rebuild`). Only the material differs:
spreadsheet-friendly CSV files with the official translation alongside, filled
in by people. How a team divides the files is up to the team; nothing here
assigns, claims or tracks who does what.

A human workspace and an AI workspace are different things and are not mixed.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Callable

from bg3loc.ai import checks, markup
from bg3loc.ai.pipeline import check_workspace_path, prepare, rebuild
from bg3loc.ai.units import CATEGORY_ORDER, Unit
from bg3loc.ai.workspace import CATEGORY_LABELS, WorkspaceError, _iso, _now, _slices_by_category

VERSION = "bg3loc-human-workspace/1"
DEFAULT_ROWS_PER_FILE = 5000
COLUMNS = ["編號", "類別", "分組", "說話者", "接續編號", "英文原文", "官方繁中", "譯文", "備註"]
REPORT_COLUMNS = ["檔案", "編號", "嚴重度", "問題", "英文原文", "譯文"]
Log = Callable[[str], None]


def _internal(root: Path) -> Path:
    return Path(root).resolve() / "_bg3loc"


def load_meta(root: Path) -> dict[str, Any]:
    path = _internal(root) / "human.json"
    meta = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    if not meta or meta.get("version") != VERSION:
        raise WorkspaceError("NOT_A_HUMAN_WORKSPACE", f"{Path(root).resolve()} 不是 bg3loc 人工翻譯工作區")
    return meta


def extract(
    game_dir: Path | None,
    output: Path,
    *,
    source: str = "English",
    target: str = "ChineseTraditional",
    rows_per_file: int = DEFAULT_ROWS_PER_FILE,
    research: str = "auto",
    dialogue: str = "auto",
    speakers: str = "auto",
    log: Log = print,
) -> dict[str, Any]:
    check_workspace_path(output)
    root = Path(output).resolve()
    if root.exists() and any(root.iterdir()):
        raise WorkspaceError("OUTPUT_EXISTS", f"{root} 已存在且不是空資料夾，請指定新的位置")
    internal = _internal(root)
    unitset, extra, aligned = prepare(game_dir, internal / "work", source=source, target=target,
                                      research=research, dialogue=dialogue, speakers=speakers, log=log)
    official = {str(r["contentUid"]): str(((r.get("locales") or {}).get(target) or {}).get("text", ""))
                for r in aligned}
    (root / "csv").mkdir()
    rank = {c: i for i, c in enumerate(CATEGORY_ORDER, 1)}
    files: list[dict[str, Any]] = []
    index: list[dict[str, Any]] = []
    for cat, slices in _slices_by_category(unitset.units):
        # Row ids first, so a branch can point at any row of its category.
        ids: dict[str, str] = {}
        n = 0
        for group in slices:
            for u in group:
                n += 1
                for uid in u.uids:
                    ids[uid] = f"{cat}-{n:06d}"
        chunks: list[list[Unit]] = [[]]
        for group in slices:  # a related group is never split across files
            if chunks[-1] and len(chunks[-1]) + len(group) > rows_per_file:
                chunks.append([])
            chunks[-1].extend(group)
        for k, chunk in enumerate(chunks, 1):
            name = f"{rank.get(cat, 99):02d}-{cat}-{k:03d}.csv"
            prev: Unit | None = None
            with (root / "csv" / name).open("w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                w.writerow(COLUMNS)
                for u in chunk:
                    rid = ids[u.uids[0]]
                    after = ""
                    if u.parent and u.parent in ids and not (prev is not None and u.parent in prev.uids):
                        after = ids[u.parent]
                    w.writerow([rid, CATEGORY_LABELS.get(cat, cat), u.group, u.sp, after, u.en,
                                official.get(u.uids[0], ""), "", ""])
                    index.append({"id": rid, "uids": u.uids, "en": u.en})
                    prev = u
            files.append({"file": name, "cat": cat, "rows": len(chunk)})
    with (internal / "rows.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for rec in index:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    meta = {
        "version": VERSION,
        "created": _iso(_now()),
        "source": source,
        "target": target,
        "files": files,
        "rows": len(index),
        "uids": sum(len(r["uids"]) for r in index),
        "skipped": len(unitset.skipped),
        **extra,
    }
    (internal / "human.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (root / "說明.md").write_text(_guide(root), encoding="utf-8")
    log(f"完成：{meta['rows']} 列（涵蓋 {meta['uids']} 句），{len(files)} 個 CSV 檔，略過 {meta['skipped']} 句內部字串")
    return meta


def _index(root: Path) -> dict[str, dict[str, Any]]:
    out = {}
    with (_internal(root) / "rows.jsonl").open(encoding="utf-8") as f:
        for line in f:
            rec = json.loads(line)
            out[rec["id"]] = rec
    return out


def check(root: Path, report: Path | None = None) -> dict[str, Any]:
    """Read every CSV, validate the filled 譯文 cells and write the report."""
    result, _ = _check(root, report)
    return result


def _check(root: Path, report: Path | None = None) -> tuple[dict[str, Any], dict[str, str]]:
    root = Path(root).resolve()
    load_meta(root)
    index = _index(root)
    problems: list[list[str]] = []
    accepted: dict[str, str] = {}
    invalid: set[str] = set()
    where: dict[str, str] = {}
    for path in sorted((root / "csv").glob("*.csv")):
        try:
            with path.open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
        except UnicodeDecodeError:
            raise WorkspaceError("CSV_NOT_UTF8", f"{path.name} 不是 UTF-8 編碼。"
                                 "用 Excel 存檔時請選「CSV UTF-8（逗號分隔）」") from None
        if rows and ("編號" not in rows[0] or "譯文" not in rows[0]):
            raise WorkspaceError("CSV_COLUMNS_MISSING", f"{path.name} 缺少「編號」或「譯文」欄，請不要改欄位名稱")
        for row in rows:
            rid = (row.get("編號") or "").strip()
            zh = (row.get("譯文") or "").replace("\r\n", "\n").replace("\r", "\n")
            if not zh.strip():
                continue
            rec = index.get(rid)
            if rec is None:
                problems.append([path.name, rid, "錯誤", "找不到這個編號（編號欄被改動？）", "", zh])
                continue
            if rid in where:
                if accepted.get(rid) != zh:
                    problems.append([path.name, rid, "錯誤", f"同一個編號在 {where[rid]} 已有不同的譯文", rec["en"], zh])
                    invalid.add(rid)
                continue
            where[rid] = path.name
            errors = markup.check_raw(rec["en"], zh)
            for msg in errors:
                problems.append([path.name, rid, "錯誤", msg, rec["en"], zh])
            for msg in checks.style_problems(zh):
                problems.append([path.name, rid, "提醒", msg, rec["en"], zh])
            if errors:
                invalid.add(rid)
            accepted[rid] = zh
    for rid in invalid:
        accepted.pop(rid, None)
    report = Path(report) if report else root / "檢查報告.csv"
    with report.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(REPORT_COLUMNS)
        w.writerows(problems)
    errors = sum(1 for p in problems if p[2] == "錯誤")
    result = {
        "status": "ok" if not errors else "fix",
        "rows": len(index),
        "translated": len(accepted) + len(invalid),
        "valid": len(accepted),
        "errors": errors,
        "warnings": len(problems) - errors,
        "report": str(report),
        "message": ("沒有錯誤，可以執行 human build" if not errors else
                    "有錯誤的列不會被採用；請照檢查報告修正 CSV 後再檢查一次"),
    }
    return result, accepted


def _checked(root: Path, skip_invalid: bool) -> tuple[dict[str, Any], dict[str, str]]:
    result, accepted = _check(root)
    if result["errors"] and not skip_invalid:
        raise WorkspaceError("TRANSLATION_INVALID",
                             f"有 {result['errors']} 個錯誤，詳見 {result['report']}；"
                             "修正後再執行，或加 --skip-invalid 只採用沒有錯誤的列")
    return result, accepted


def accepted_translations(root: Path, skip_invalid: bool = False) -> dict[str, str]:
    """{ContentUid: text} of every filled row that passes the check."""
    root = Path(root).resolve()
    _, accepted = _checked(root, skip_invalid)
    index = _index(root)
    return {uid: zh for rid, zh in accepted.items() for uid in index[rid]["uids"]}


def build(root: Path, output: Path | None = None, skip_invalid: bool = False, log: Log = print) -> dict[str, Any]:
    """Rebuild the language file from the filled CSVs. Empty 譯文 keeps the official text."""
    check_workspace_path(root)
    root = Path(root).resolve()
    meta = load_meta(root)
    result, accepted = _checked(root, skip_invalid)
    index = _index(root)

    def translations() -> dict[str, dict[str, Any]]:
        return {uid: {"text": zh, "by": "human"} for rid, zh in accepted.items() for uid in index[rid]["uids"]}

    built = rebuild(meta, translations, _internal(root), root, output, log)
    built["translatedRows"] = len(accepted)
    built["skippedInvalidRows"] = result["translated"] - result["valid"]
    built["warnings"] = result["warnings"]
    return built


def _guide(root: Path) -> str:
    return f"""# 人工翻譯素材說明

工作區：`{root}`

## 檔案

- `csv\\`：翻譯素材，依類別分檔（介面、法術、被動、狀態、任務日誌、對話……）。同一個法術或同一段對話不會被拆到兩個檔。
- `檢查報告.csv`：執行檢查後產生，列出有問題的列。
- `_bg3loc\\`：程式用的資料，請勿改動。

## 欄位

| 欄位 | 說明 |
|---|---|
| 編號 | 程式用來對應句子，**請勿修改** |
| 類別、分組 | 這句屬於哪一類；同一分組是同一個法術、同一段對話 |
| 說話者 | 對話的說話者（玩家、旁白或角色英文名） |
| 接續編號 | 對話分支：這句接在哪一句後面（空白表示接上一列） |
| 英文原文 | 原文，含遊戲標記 |
| 官方繁中 | 官方現有譯文，僅供參考 |
| 譯文 | **只填這一欄**。留白表示沿用官方譯文 |
| 備註 | 自由使用，程式不讀 |

## 填寫規則

1. 英文原文裡的 `<LSTag …>…</LSTag>`、`<br>`、`<i>…</i>` 等標記要原樣保留在譯文裡，只翻譯標記之間的文字。
2. `[1]`、`[2]` 這類參數要保留，數量和編號不能變。
3. 可以排序、篩選、把檔案分給不同人；只要「編號」和「譯文」兩欄還在，程式就讀得回來。
4. 用 Excel 存檔時請選「CSV UTF-8（逗號分隔）」，檔名和位置不要變。
5. 譯文若以 `=`、`+`、`-`、`@` 開頭，Excel 會當成公式；請在儲存格格式設為「文字」後再輸入。

## 流程

```powershell
# 檢查（可隨時執行，不會改動 CSV）
python -m bg3loc human check --dir "{root}"
# 裝進遊戲（只複製一個 Mod 檔到遊戲的 Mods 資料夾，重開遊戲即生效）
python -m bg3loc human install-mod --dir "{root}"
# 移除
python -m bg3loc human uninstall-mod --dir "{root}"
```

- 「錯誤」（標記或參數不符）的列不會被採用，修正後再檢查。
- 「提醒」（半形標點、刪節號、非台灣用語）不會擋下安裝，由譯者自行判斷。
- 遊戲檔案不會被修改。Mod 只含你們翻的句子，可以分享。
- 另有 `human build`：重建完整語言檔（含未改動的官方譯文，**僅供自用，請勿散布**），需要手動覆蓋遊戲檔，一般用不到。
"""
