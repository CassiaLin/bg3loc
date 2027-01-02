"""File-based AI translation workspace: batches, claims, submissions and terms.

All state lives in files under the workspace root so that any agent (Codex,
Claude Code, agy, ...) can continue where another stopped, and several agents
can work in the same folder at once.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import os
import re
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from bg3loc.ai import checks, markup
from bg3loc.ai.units import CATEGORY_ORDER, Unit, UnitSet, find_terms, group_slices

VERSION = "bg3loc-ai-workspace/1"
DEFAULT_BUDGET = 6000
DEFAULT_LEASE_MINUTES = 120
# A single-word term seen this often in lowercase is an ordinary word: hint only.
LOOSE_TERM_MIN_LOWERCASE = 5
_WORD = re.compile(r"[A-Za-z][A-Za-z']*")
# Text before a word ends a sentence (or is empty / an opening quote or markup).
_SENTENCE_START = re.compile(r"(^|[.!?…:]\s*|^\W*|[*\"“‘(\[]\s*)$")
_TAG = re.compile(r"<[^>]*>")
CATEGORY_LABELS = {
    "ui": "介面文字", "appearance": "創角外觀選項", "spell": "法術與動作", "passive": "被動能力", "status": "狀態",
    "item": "物品", "stats": "其他遊戲數值", "quest": "任務日誌", "dialogue": "對話",
    "bark": "角色隨口台詞", "short": "短字串（未分類）", "text": "內文（未分類）",
    "new": "官方繁中原本沒有翻譯的句子",
}

# Character-creation option slots (SlotName / MaterialType / preset list).
SLOT_LABELS = {
    "Hair": "髮型", "Beard": "鬍型", "Head": "臉型", "Horns": "角",
    "DragonbornChin": "龍裔下巴角冠", "DragonbornJaw": "龍裔下顎角冠", "DragonbornTop": "龍裔頭頂角冠",
    "Tail": "尾巴", "Piercing": "穿環（單一部件）", "PiercingSet": "穿環組合", "Private Parts": "生殖器",
    "Tattoo": "刺青", "Makeup": "妝容", "LipsMakeup": "唇妝", "Scar": "疤痕", "Passive": "外觀特徵",
    "HairHighlight": "挑染", "HairGraying": "白髮", "HornColor": "角的顏色", "HornTipColor": "角尖顏色",
    "EyeColor": "眼睛顏色", "HairColor": "髮色", "SkinColor": "膚色",
}
APPEARANCE_NOTE = ("創角畫面的外觀選項名，slot 是選項類別。譯名要讓人看得出是這類選項，"
                   "規則見 AGENTS.md「創角外觀選項」。")


def slot_label(slot: str) -> str:
    return SLOT_LABELS.get(slot, slot)


class WorkspaceError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


# ---------------------------------------------------------------- helpers

def estimate_tokens(text: str) -> int:
    cjk = sum(1 for c in text if "⺀" <= c <= "鿿" or "＀" <= c <= "￯")
    return cjk + (len(text) - cjk + 3) // 4


START_PACK_FORMAT = "bg3loc-start/1"


def _en_hash(en: str) -> str:
    return hashlib.sha256(en.encode("utf-8")).hexdigest()[:16]


def _same(en: str) -> str:
    return en


def _read_start_pack(path: Path) -> dict[str, Any]:
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            header = json.loads(f.readline())
            if header.get("format") != START_PACK_FORMAT:
                raise ValueError(header.get("format"))
            by_uid: dict[str, tuple[str, dict[str, Any]]] = {}
            by_text: dict[str, dict[str, Any]] = {}
            at = header.get("created", "")
            for line in f:
                row = json.loads(line)
                rec = {"zh": row["zh"], "by": row.get("by", ""), "at": at}
                if row.get("uid"):
                    rec["uid"] = row["uid"]
                for uid in row["uids"]:
                    by_uid[uid] = (row["h"], rec)
                by_text.setdefault(row["h"], rec)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        raise WorkspaceError("NOT_A_START_PACK", f"{path} 不是 bg3loc 起點包（{exc}）") from exc
    return {"terms": header.get("terms") or {}, "by_uid": by_uid, "by_text": by_text}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def _dump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def _write_json(path: Path, obj: Any) -> None:
    _write_text(path, json.dumps(obj, ensure_ascii=False, indent=1) + "\n")


def _read_json(path: Path, default: Any = None) -> Any:
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    out = []
    for n, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("```"):
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise WorkspaceError("RETURN_JSON_INVALID", f"{path.name} 第 {n} 行不是有效的 JSON：{exc.msg}") from None
        if not isinstance(value, dict):
            raise WorkspaceError("RETURN_JSON_INVALID", f"{path.name} 第 {n} 行必須是 JSON 物件")
        out.append(value)
    return out


class Workspace:
    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()
        self.internal = self.root / "_bg3loc"

    # ------------------------------------------------------------ layout
    @property
    def meta_path(self) -> Path:
        return self.internal / "workspace.json"

    def meta(self) -> dict[str, Any]:
        meta = _read_json(self.meta_path)
        if not meta or meta.get("version") != VERSION:
            raise WorkspaceError("NOT_A_WORKSPACE", f"{self.root} 不是 bg3loc AI 翻譯工作區")
        return meta

    def units(self, batch: str) -> dict[int, dict[str, Any]]:
        data = _read_json(self.internal / "units" / f"{batch}.json")
        if data is None:
            raise WorkspaceError("UNKNOWN_BATCH", f"找不到批次 {batch}")
        return {int(k): v for k, v in data.items()}

    def done(self, batch: str) -> dict[int, dict[str, Any]]:
        out: dict[int, dict[str, Any]] = {}
        for rec in _read_jsonl(self.internal / "done" / f"{batch}.jsonl"):
            out[int(rec["id"])] = rec
        return out

    def terms(self) -> dict[str, dict[str, Any]]:
        return _read_json(self.root / "terms.json", {})

    @contextmanager
    def lock(self, timeout: float = 60.0) -> Iterator[None]:
        path = self.internal / "lock"
        deadline = time.monotonic() + timeout
        while True:
            try:
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                break
            except FileExistsError:
                try:
                    if time.time() - path.stat().st_mtime > 600:
                        path.unlink(missing_ok=True)  # stale lock from a crashed process
                        continue
                except FileNotFoundError:
                    continue
                if time.monotonic() > deadline:
                    raise WorkspaceError("WORKSPACE_BUSY", "工作區正被其他程序使用，請稍後再試") from None
                time.sleep(0.2)
        try:
            yield
        finally:
            path.unlink(missing_ok=True)

    # ------------------------------------------------------------ create
    def create(
        self,
        unitset: UnitSet,
        *,
        source: str,
        target: str,
        extra: dict[str, Any],
        budget: int = DEFAULT_BUDGET,
        style: str = "",
        glossary: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        # The pipeline may already have staged its work files under _bg3loc/work.
        if self.root.exists() and any(p.name != "_bg3loc" for p in self.root.iterdir()):
            raise WorkspaceError("OUTPUT_EXISTS", f"{self.root} 已存在且不是空資料夾，請指定新的位置")
        if self.meta_path.exists():
            raise WorkspaceError("OUTPUT_EXISTS", f"{self.root} 已經是一個工作區，請指定新的位置")
        (self.internal / "units").mkdir(parents=True)
        (self.internal / "done").mkdir()
        (self.internal / "claims").mkdir()
        batches: list[dict[str, Any]] = []
        counters: dict[str, int] = {}
        for cat, slices in _slices_by_category(unitset.units):
            current: list[Unit] = []
            size = 0
            for group in slices:
                costs = [_cost(u) for u in group]
                # Keep a related group together unless it alone exceeds the budget.
                if current and size + sum(costs) > budget:
                    batches.append(self._write_batch(cat, current, counters))
                    current, size = [], 0
                for u, cost in zip(group, costs):
                    if current and size + cost > budget:
                        batches.append(self._write_batch(cat, current, counters))
                        current, size = [], 0
                    current.append(u)
                    size += cost
            if current:
                batches.append(self._write_batch(cat, current, counters))
        with (self.root / "skipped.jsonl").open("w", encoding="utf-8", newline="\n") as f:
            for rec in unitset.skipped:
                f.write(_dump(rec) + "\n")
        terms = {en: {"zh": zh, "status": "locked", "by": "glossary"} for en, zh in (glossary or {}).items()}
        _write_json(self.root / "terms.json", terms)
        meta = {
            "version": VERSION,
            "created": _iso(_now()),
            "source": source,
            "target": target,
            "budget": budget,
            "batches": batches,
            "units": sum(b["rows"] for b in batches),
            "uids": sum(b["uids"] for b in batches),
            "skipped": len(unitset.skipped),
            "style": style,
            **extra,
        }
        _write_json(self.meta_path, meta)
        self.write_docs()
        return meta

    def write_docs(self) -> dict[str, Any]:
        """(Re)write AGENTS.md / CLAUDE.md from the current rules; progress is untouched."""
        style = self.meta().get("style", "")
        _write_text(self.root / "AGENTS.md", _agents_md(self.root, style))
        _write_text(self.root / "CLAUDE.md", "請先閱讀並完全遵守同資料夾的 AGENTS.md。\n\n@AGENTS.md\n")
        return {"status": "ok", "agents": str(self.root / "AGENTS.md")}

    def _write_batch(self, cat: str, units: list[Unit], counters: dict[str, int]) -> dict[str, Any]:
        counters[cat] = counters.get(cat, 0) + 1
        batch = f"{cat}-{counters[cat]:04d}"
        rel = Path("batches") / cat / f"{batch}.jsonl"
        lines, store, tokens = [], {}, 0
        uid_to_id: dict[str, int] = {}
        prev: Unit | None = None
        for i, u in enumerate(units, 1):
            row = _row(i, u)
            same_group = prev is not None and prev.group == u.group and bool(u.group)
            # Speaker only when it changes; branch target only when not the previous row.
            if u.sp and not (same_group and prev.sp == u.sp):
                row["sp"] = u.sp
            if u.cat == "appearance" and not same_group:
                row["slot"] = slot_label(u.group)
            if u.parent and u.parent in uid_to_id and not (prev is not None and u.parent in prev.uids):
                row["after"] = uid_to_id[u.parent]
            line = _dump(row)
            tokens += estimate_tokens(line) + 1
            lines.append(line)
            rec = {"uids": u.uids, "en": u.en, "t": u.enc.text, "m": u.enc.to_dict(), "v": u.versions}
            if u.cat == "appearance":
                rec["slot"] = slot_label(u.group)
            for k in ("sp", "after"):
                if k in row:
                    rec[k] = row[k]
            store[str(i)] = rec
            for uid in u.uids:
                uid_to_id[uid] = i
            prev = u
        _write_text(self.root / rel, "\n".join(lines) + "\n")
        _write_json(self.internal / "units" / f"{batch}.json", store)
        return {"id": batch, "cat": cat, "path": rel.as_posix(), "rows": len(units),
                "uids": sum(len(u.uids) for u in units), "tokens": tokens}

    # ------------------------------------------------------------ next
    def next(self, agent: str, lease_minutes: int = DEFAULT_LEASE_MINUTES,
             category: str | None = None) -> dict[str, Any]:
        agent = _agent_name(agent)
        with self.lock():
            meta = self.meta()
            now = _now()
            held, free, waiting = None, None, 0
            for b in meta["batches"]:
                if category and b["cat"] != category:
                    continue
                pending = self._pending(b["id"])
                if not pending:
                    continue
                claim = _read_json(self.internal / "claims" / f"{b['id']}.json")
                active = claim and datetime.fromisoformat(claim["expires"]) > now
                if active and claim["agent"] == agent:
                    held = b
                    break
                if active:
                    waiting += 1
                    continue
                if free is None:
                    free = b
            chosen = held or free
            if chosen is None:
                if waiting:
                    return {"status": "wait", "message": f"剩下的 {waiting} 批都已被其他 agent 領取，稍後再試"}
                return {"status": "done", "message": "所有批次都已完成，可以執行 bg3loc ai build"}
            _write_json(self.internal / "claims" / f"{chosen['id']}.json",
                        {"agent": agent, "at": _iso(now), "expires": _iso(now + timedelta(minutes=lease_minutes))})
            task = self._write_task(chosen, self._pending(chosen["id"]))
            return {
                "status": "ok",
                "batch": chosen["id"],
                "category": CATEGORY_LABELS.get(chosen["cat"], chosen["cat"]),
                "task": str(task),
                "return": str(self.root / "returns" / f"{chosen['id']}.jsonl"),
                "rows": len(self._pending(chosen["id"])),
                "message": "翻譯 task 檔每一列寫入 return 檔，接著執行 submit 指令",
                "submit": f'{cli_command()} ai submit --dir "{self.root}" --agent {agent} "{self.root / "returns" / (chosen["id"] + ".jsonl")}"',
            }

    def _pending(self, batch: str) -> list[int]:
        done = self.done(batch)
        return [i for i in self.units(batch) if i not in done]

    def _header(self, batch: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
        terms = self.terms()
        text = "\n".join(r["en"] for r in rows)
        found = find_terms(text, terms)
        loose = self.loose_terms(found)
        header: dict[str, Any] = {"batch": batch["id"], "cat": CATEGORY_LABELS.get(batch["cat"], batch["cat"])}
        strict = {t: checks.term_label(terms[t]) for t in found if t not in loose}
        hints = {t: checks.term_label(terms[t]) for t in found if t in loose}
        if strict:
            header["terms"] = strict
        if hints:
            header["hint"] = hints
        if batch["cat"] == "appearance":
            header["note"] = APPEARANCE_NOTE
        examples = self._examples(batch["cat"], exclude=batch["id"])
        if examples:
            header["examples"] = examples
        return header

    def word_freq(self) -> dict[str, dict[str, int]]:
        """Corpus counts per word (built once, cached): `lower` = occurrences written
        in lowercase, `capmid` = capitalized occurrences not at a sentence start."""
        cached = getattr(self, "_word_freq", None)
        if cached is not None:
            return cached
        path = self.internal / "word-freq.json"
        freq = _read_json(path)
        if not isinstance(freq, dict) or freq.get("version") != 2:
            lower: dict[str, int] = {}
            capmid: dict[str, int] = {}
            for b in self.meta()["batches"]:
                for u in self.units(b["id"]).values():
                    text = _TAG.sub("", u["en"])  # markup and attribute values are not prose
                    for m in _WORD.finditer(text):
                        w = m.group(0)
                        if w.islower():
                            lower[w] = lower.get(w, 0) + 1
                        elif w[0].isupper() and not _SENTENCE_START.search(text[:m.start()]):
                            key = w.lower()
                            capmid[key] = capmid.get(key, 0) + 1
            freq = {"version": 2, "lower": lower, "capmid": capmid}
            _write_json(path, freq)
        self._word_freq = freq
        return freq

    def loose_terms(self, found) -> set[str]:
        """Single-word terms that are mostly ordinary English words (e.g. Light, Help):
        common in lowercase and rarely capitalized mid-sentence. They are hints, not
        enforced, because a sentence-initial capital does not make them the proper noun.
        Game terms like Advantage stay enforced: they are capitalized mid-sentence."""
        terms = self.terms()
        # Terms from the user's glossary stay enforced; noterm still covers exceptions.
        candidates = [t for t in found if _WORD.fullmatch(t) and terms.get(t, {}).get("status") != "locked"]
        if not candidates:
            return set()
        freq = self.word_freq()
        out = set()
        for t in candidates:
            low = freq["lower"].get(t.lower(), 0)
            cap = freq["capmid"].get(t.lower(), 0)
            if low >= LOOSE_TERM_MIN_LOWERCASE and low > cap:
                out.add(t)
        return out

    def _examples(self, cat: str, exclude: str, limit: int = 3) -> list[dict[str, str]]:
        picks: list[tuple[int, dict[str, str]]] = []
        for b in self.meta()["batches"]:
            if b["cat"] != cat or b["id"] == exclude:
                continue
            units = None
            for rec in self.done(b["id"]).values():
                units = units or self.units(b["id"])
                en = units[int(rec["id"])]["t"]
                if 8 <= len(en) <= 240:
                    picks.append((len(en), {"en": en, "zh": rec["zh"]}))
            if len(picks) >= 30:
                break
        picks.sort(key=lambda p: -p[0])
        return [p[1] for p in picks[:limit]]

    def _write_task(self, batch: dict[str, Any], ids: list[int], fixes: dict[int, list[str]] | None = None) -> Path:
        units = self.units(batch["id"])
        rows = []
        shown = set(ids)
        slot = None
        for i in ids:
            u = units[i]
            row: dict[str, Any] = {"id": i, "en": u["t"]}
            if len(u["uids"]) > 1:
                row["n"] = len(u["uids"])
            if u.get("slot") and u["slot"] != slot:
                row["slot"] = slot = u["slot"]
            if u.get("sp"):
                row["sp"] = u["sp"]
            if u.get("after") in shown:
                row["after"] = u["after"]
            if u.get("prev"):
                row["prev"] = u["prev"]
            if fixes and i in fixes:
                row["fix"] = fixes[i]
            rows.append(row)
        header = self._header(batch, [{"en": units[i]["en"]} for i in ids])
        name = f"{batch['id']}.retry.jsonl" if fixes else f"{batch['id']}.jsonl"
        path = self.root / "tasks" / name
        _write_text(path, "\n".join(_dump(r) for r in [header, *rows]) + "\n")
        return path

    # ------------------------------------------------------------ review by slot
    def appearance_review(self, slots: dict[str, str]) -> list[dict[str, Any]]:
        """Current translations of character-creation options, one row per
        (slot, unit, text), ordered by slot then English. `slots` maps
        ContentUid -> slot (from the game's character-creation files), so this
        also works for workspaces extracted before options had their own batches.
        `uids` lists the uids when only some of the unit's uids are in the row;
        `mixed` marks units that also serve something else (split those with
        revise `uid` overrides)."""
        rows = []
        for b in self.meta()["batches"]:
            units = self.units(b["id"])
            done = self.done(b["id"])
            for i, u in units.items():
                mine = [x for x in u["uids"] if x in slots]
                if not mine:
                    continue
                rec = done.get(i)
                split: dict[tuple[str, str | None], list[str]] = {}
                for uid in mine:
                    zh = (rec.get("uid") or {}).get(uid, rec["zh"]) if rec else None
                    split.setdefault((slots[uid], zh), []).append(uid)
                for (slot, zh), uids in split.items():
                    row: dict[str, Any] = {"slot": slot_label(slot), "batch": b["id"], "id": i,
                                           "en": u["en"], "zh": zh}
                    if len(uids) < len(u["uids"]):
                        row["uids"] = uids
                    if len(mine) < len(u["uids"]):
                        row["mixed"] = True
                    rows.append(row)
        order = {label: n for n, label in enumerate(SLOT_LABELS.values())}
        rows.sort(key=lambda r: (order.get(r["slot"], len(order)), r["slot"], r["en"].casefold(), r["batch"], r["id"]))
        return rows

    # ------------------------------------------------------------ item names
    def items_review(self, links: list[dict[str, Any]], mismatch_only: bool = False) -> list[dict[str, Any]]:
        """Item names next to their descriptions and book texts. `links` are
        {name, dn, desc, book} ContentUid records from the game's item data.
        One row per (name unit, translation); `items` lists each distinct
        description/book pair. `titleMismatch` marks names whose book text opens
        with a bold title equal to the English name but translated differently."""
        from bg3loc.ai.items import book_title, same_name
        wanted = {x for ln in links for x in (ln["dn"], ln["desc"], ln["book"]) if x}
        where: dict[str, tuple[str, int, str, str | None]] = {}
        for b in self.meta()["batches"]:
            units = self.units(b["id"])
            done = self.done(b["id"])
            for i, u in units.items():
                rec = done.get(i)
                for uid in u["uids"]:
                    if uid in wanted:
                        zh = (rec.get("uid") or {}).get(uid, rec["zh"]) if rec else None
                        where[uid] = (b["id"], i, u["en"], zh)

        def ref(uid: str | None, cut: int | None = None) -> dict[str, Any] | None:
            if not uid or uid not in where:
                return None
            batch, i, en, zh = where[uid]
            out: dict[str, Any] = {"batch": batch, "id": i,
                                   "en": en[:cut] if cut else en, "zh": zh[:cut] if cut and zh else zh}
            if cut:
                title_en, title_zh = book_title(en), book_title(zh)
                if title_en:
                    out["title"] = {"en": title_en, "zh": title_zh}
            return out

        rows: dict[tuple[str, int, str | None], dict[str, Any]] = {}
        for ln in links:
            if ln["dn"] not in where:
                continue
            batch, i, en, zh = where[ln["dn"]]
            row = rows.setdefault((batch, i, zh), {"batch": batch, "id": i, "en": en, "zh": zh, "items": []})
            desc, book = ref(ln["desc"]), ref(ln["book"], 200)
            for item in row["items"]:
                if item.get("desc") == desc and item.get("book") == book:
                    if ln["name"] and ln["name"] not in item["names"]:
                        item["names"].append(ln["name"])
                    break
            else:
                item = {"names": [ln["name"]] if ln["name"] else []}
                if desc:
                    item["desc"] = desc
                if book:
                    item["book"] = book
                row["items"].append(item)
            title = (book or {}).get("title")
            if title and same_name(title["en"], en) and title["zh"] and zh \
                    and not same_name(title["zh"], zh):
                row["titleMismatch"] = True
        out = [r for r in rows.values() if r.get("titleMismatch") or not mismatch_only]
        out.sort(key=lambda r: (r["en"].casefold(), r["batch"], r["id"]))
        return out

    # ------------------------------------------------------------ submit
    def submit(self, path: Path, agent: str, batch: str | None = None) -> dict[str, Any]:
        agent = _agent_name(agent)
        path = Path(path)
        rows = _read_jsonl(path)
        header_batch = next((str(r["batch"]) for r in rows if "batch" in r and "id" not in r), None)
        batch = batch or header_batch or path.name.split(".")[0]
        with self.lock():
            meta = self.meta()
            binfo = next((b for b in meta["batches"] if b["id"] == batch), None)
            if binfo is None:
                raise WorkspaceError("UNKNOWN_BATCH", f"找不到批次 {batch}；請用 --batch 指定，或保留檔名")
            units = self.units(batch)
            terms = self.terms()
            accepted: list[dict[str, Any]] = []
            failed: dict[int, list[str]] = {}
            new_terms: dict[str, dict[str, Any]] = {}
            seen: set[int] = set()
            for r in rows:
                if "id" not in r:
                    continue
                errors: list[str] = []
                try:
                    i = int(r["id"])
                except (TypeError, ValueError):
                    failed.setdefault(-1, []).append(f"id 不是數字：{r.get('id')!r}")
                    continue
                if i not in units:
                    failed.setdefault(i, []).append("這個 id 不在本批次")
                    continue
                if i in seen:
                    failed.setdefault(i, []).append("同一個 id 回傳了兩次")
                    continue
                seen.add(i)
                zh = r.get("zh")
                if not isinstance(zh, str) or not zh.strip():
                    failed[i] = ["zh 必須是非空字串"]
                    continue
                u = units[i]
                errors += _text_errors(u, zh)
                row_terms = r.get("term") or {}
                if not isinstance(row_terms, dict):
                    errors.append('term 必須是 {"英文":"中文"} 物件')
                    row_terms = {}
                for en_t, zh_t in row_terms.items():
                    if not isinstance(en_t, str) or not isinstance(zh_t, str) or not en_t.strip() or not zh_t.strip():
                        errors.append("term 的英文與中文都必須是非空字串")
                        continue
                    known = terms.get(en_t) or new_terms.get(en_t)
                    if known and zh_t not in checks.term_choices(known):
                        errors.append(f"術語「{en_t}」已登記為「{checks.term_label(known)}」，請沿用")
                active_terms = {**terms, **new_terms}
                for en_t, zh_t in row_terms.items():
                    if isinstance(en_t, str) and isinstance(zh_t, str) and en_t not in active_terms:
                        active_terms[en_t] = {"zh": zh_t}
                noterm = r.get("noterm") or []
                exempt = set(noterm) if isinstance(noterm, list) else set()
                exempt |= self.loose_terms(find_terms(u["en"], active_terms))
                errors += checks.term_problems(u["en"], zh, active_terms, exempt)
                if errors:
                    failed[i] = errors
                    continue
                for en_t, zh_t in row_terms.items():
                    if en_t not in terms and en_t not in new_terms:
                        new_terms[en_t] = {"zh": zh_t, "status": "provisional", "by": agent, "at": _iso(_now())}
                rec = {"id": i, "zh": zh, "by": agent, "at": _iso(_now())}
                if r.get("q"):
                    rec["q"] = str(r["q"])
                accepted.append(rec)
            if accepted:
                done_path = self.internal / "done" / f"{batch}.jsonl"
                done_path.parent.mkdir(parents=True, exist_ok=True)
                with done_path.open("a", encoding="utf-8", newline="\n") as f:
                    for rec in accepted:
                        f.write(_dump(rec) + "\n")
            if new_terms:
                terms.update(new_terms)
                _write_json(self.root / "terms.json", terms)
            pending = self._pending(batch)
            result: dict[str, Any] = {
                "status": "ok" if not failed else "fix",
                "batch": batch,
                "accepted": len(accepted),
                "rejected": len(failed),
                "pending": len(pending),
                "newTerms": sorted(new_terms),
            }
            if failed:
                result["errors"] = [{"id": i, "errors": e} for i, e in sorted(failed.items())]
                retry_ids = [i for i in pending if i in failed]
                if retry_ids:
                    result["retryTask"] = str(self._write_task(binfo, retry_ids, failed))
                result["message"] = "立刻只重翻 retryTask 裡的列，覆寫回填檔後執行 then 指令；不要停下來回報"
                result["then"] = (f'{cli_command()} ai submit --dir "{self.root}" --agent {agent} '
                                  f'"{self.root / "returns" / (batch + ".jsonl")}"')
            claim_path = self.internal / "claims" / f"{batch}.json"
            if not pending:
                claim_path.unlink(missing_ok=True)
                for leftover in (self.root / "tasks").glob(f"{batch}.*"):
                    leftover.unlink(missing_ok=True)
                result["message"] = "本批完成。不要回報或總結，立刻執行 then 指令領下一批"
                result["then"] = f'{cli_command()} ai next --dir "{self.root}" --agent {agent}'
            return result

    # ------------------------------------------------------------ revise
    def revise(self, path: Path, agent: str, note: str = "") -> dict[str, Any]:
        """Replace accepted translations after review (JSONL {batch, id, zh, before?, noterm?, resolve?, uid?}).
        `resolve: true` clears the row's `q` flag; the note is kept under `qResolved`.
        `uid: {ContentUid: zh}` gives some of the row's uids their own text (the same
        English used in different senses); it replaces the row's earlier map, `{}`
        clears it. Overrides are checked for markup but not for terms."""
        agent = _agent_name(agent)
        rows = _read_jsonl(Path(path))
        with self.lock():
            meta = self.meta()
            known = {b["id"] for b in meta["batches"]}
            terms = self.terms()
            by_batch: dict[str, list[dict[str, Any]]] = {}
            errors: list[dict[str, Any]] = []
            for r in rows:
                b, i, zh = str(r.get("batch", "")), r.get("id"), r.get("zh")
                if b not in known or not isinstance(i, int):
                    errors.append({"batch": b, "id": i, "errors": ["batch 或 id 無效"]})
                    continue
                if not isinstance(zh, str) or not zh.strip():
                    errors.append({"batch": b, "id": i, "errors": ["zh 必須是非空字串"]})
                    continue
                by_batch.setdefault(b, []).append(r)
            plan: list[tuple[str, dict[int, dict[str, Any]], list[dict[str, Any]]]] = []
            for b, items in by_batch.items():
                units = self.units(b)
                done = self.done(b)
                changes = []
                for r in items:
                    i, zh = r["id"], r["zh"]
                    if i not in done:
                        errors.append({"batch": b, "id": i, "errors": ["這一列還沒有譯文"]})
                        continue
                    if "before" in r and r["before"] != done[i]["zh"]:
                        errors.append({"batch": b, "id": i, "errors": ["before 與目前譯文不同（可能已被修改）"]})
                        continue
                    u = units[i]
                    noterm = r.get("noterm") or []
                    exempt = set(noterm) if isinstance(noterm, list) else set()
                    exempt |= self.loose_terms(find_terms(u["en"], terms))
                    problems = _text_errors(u, zh) + checks.term_problems(u["en"], zh, terms, exempt)
                    old_uid = done[i].get("uid") or {}
                    new_uid = old_uid
                    if "uid" in r:
                        new_uid = r["uid"] if isinstance(r["uid"], dict) else None
                        if new_uid is None:
                            problems.append("uid 必須是 {ContentUid: 譯文} 物件")
                        else:
                            for uid, text in new_uid.items():
                                if uid not in u["uids"]:
                                    problems.append(f"uid {uid} 不屬於這一列")
                                elif not isinstance(text, str) or not text.strip():
                                    problems.append(f"uid {uid} 的譯文必須是非空字串")
                                else:
                                    problems += [f"uid {uid}：{e}" for e in _text_errors(u, text)]
                            if new_uid and len(new_uid) >= len(u["uids"]):
                                problems.append("uid 不能涵蓋這一列的全部 uid，請直接改 zh")
                    if problems:
                        errors.append({"batch": b, "id": i, "errors": problems})
                        continue
                    resolve = bool(r.get("resolve")) and "q" in done[i]
                    if zh != done[i]["zh"] or new_uid != old_uid or resolve:
                        changes.append({"batch": b, "id": i, "en": u["en"], "before": done[i]["zh"], "after": zh,
                                        **({"uidBefore": old_uid, "uid": new_uid} if new_uid != old_uid else {}),
                                        **({"resolved": done[i]["q"]} if resolve else {})})
                plan.append((b, done, changes))
            if errors:
                return {"status": "fix", "changed": 0, "errors": errors}
            stamp = _iso(_now())
            affected = []
            for b, done, changes in plan:
                if not changes:
                    continue
                for c in changes:
                    rec = done[c["id"]]
                    if c["after"] != c["before"] or "uid" in c:
                        rec["zh"] = c["after"]
                        if "uid" in c:
                            if c["uid"]:
                                rec["uid"] = c["uid"]
                            else:
                                rec.pop("uid", None)
                        rec["revised"] = {"by": agent, "at": stamp, **({"note": note} if note else {})}
                    if "resolved" in c:
                        rec["qResolved"] = {"q": rec.pop("q"), "by": agent, "at": stamp, **({"note": note} if note else {})}
                affected += changes
                _write_text(self.internal / "done" / f"{b}.jsonl",
                            "".join(_dump(r) + "\n" for r in done.values()))
            report = self.root / "reports" / f"revised-{_now().strftime('%Y%m%dT%H%M%S')}.jsonl"
            _write_text(report, "".join(_dump({**a, "by": agent, "note": note}) + "\n" for a in affected))
            return {"status": "ok", "changed": len(affected), "report": str(report)}

    # ------------------------------------------------------------ start pack
    def export_start(self, path: Path) -> dict[str, Any]:
        """Write a start pack: our Chinese per row, keyed by uid, plus the terms.
        English is never written; each row carries a short hash of its English so
        a later workspace can tell whether the line changed."""
        path = Path(path)
        if path.exists():
            raise WorkspaceError("OUTPUT_EXISTS", f"{path} 已存在，請指定新的檔名")
        meta = self.meta()
        rows = 0
        path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(path, "wt", encoding="utf-8", newline="\n") as f:
            header = {"format": START_PACK_FORMAT, "created": _iso(_now()), "source": meta["source"],
                      "target": meta["target"], "terms": self.terms()}
            f.write(_dump(header) + "\n")
            for b in meta["batches"]:
                units = self.units(b["id"])
                for i, rec in sorted(self.done(b["id"]).items()):
                    u = units[i]
                    f.write(_dump({"uids": u["uids"], "h": _en_hash(u["en"]), "zh": rec["zh"], "by": rec.get("by", ""),
                                   **({"uid": rec["uid"]} if rec.get("uid") else {})}) + "\n")
                    rows += 1
        return {"status": "ok", "output": str(path), "rows": rows, "terms": len(header["terms"])}

    # ------------------------------------------------------------ carry over
    def carry_over(self, old_root: Path) -> dict[str, Any]:
        """Reuse translations from an older workspace (after a game update) or from
        a start pack (`export_start`). A row is carried when its English text is
        unchanged (same uid, or the same text under another uid); a row whose
        English changed stays untranslated and gets `prev` (old Chinese, and old
        English when known) as a hint. Terms are copied (this workspace's locked
        glossary entries win). The mod identity is kept only from a workspace."""
        src = Path(old_root)
        if src.is_file():
            pack = _read_start_pack(src)
            key = _en_hash
            by_uid, by_text = pack["by_uid"], pack["by_text"]
            old_terms, old_mod = pack["terms"], None
        else:
            old = Workspace(src)
            if not old.meta_path.exists():
                raise WorkspaceError("NOT_A_WORKSPACE", f"{old.root} 不是工作區，也不是起點包")
            if old.root.resolve() == self.root.resolve():
                raise WorkspaceError("SAME_WORKSPACE", "舊工作區與新工作區是同一個資料夾")
            key = _same
            by_uid, by_text = {}, {}
            for b in old.meta()["batches"]:
                units = old.units(b["id"])
                for i, rec in old.done(b["id"]).items():
                    u = units[i]
                    for uid in u["uids"]:
                        by_uid[uid] = (u["en"], rec)
                    by_text.setdefault(u["en"], rec)
            old_terms, old_mod = old.terms(), old.meta().get("mod")
            src = old.root
        stamp = _iso(_now())
        counts = {"sameUid": 0, "sameText": 0, "changed": 0, "new": 0}
        seen: set[str] = set()
        with self.lock():
            for b in self.meta()["batches"]:
                units = self.units(b["id"])
                done = self.done(b["id"])
                touched_units = touched_done = False
                for i, u in units.items():
                    seen.update(u["uids"])
                    if i in done:
                        continue
                    k = key(u["en"])
                    hits = [by_uid[uid] for uid in u["uids"] if uid in by_uid]
                    same = [rec for en, rec in hits if en == k]
                    if same:
                        rec, how = same[0], "sameUid"
                    elif k in by_text:
                        rec, how = by_text[k], "sameText"
                    else:
                        rec, how = None, ("changed" if hits else "new")
                    counts[how] += 1
                    if rec is not None:
                        done[i] = {**{k: v for k, v in rec.items() if k not in ("id", "uid")}, "id": i,
                                   "carried": {"from": str(src), "at": stamp, "match": how}}
                        kept = {uid: t for uid, t in (rec.get("uid") or {}).items() if uid in u["uids"]}
                        if kept and len(kept) < len(u["uids"]):
                            done[i]["uid"] = kept
                        touched_done = True
                    elif hits:
                        en, prev = hits[0]
                        u["prev"] = {"en": en, "zh": prev["zh"]} if key is _same else {"zh": prev["zh"]}
                        touched_units = True
                if touched_done:
                    _write_text(self.internal / "done" / f"{b['id']}.jsonl",
                                "".join(_dump(done[k]) + "\n" for k in sorted(done)))
                if touched_units:
                    _write_json(self.internal / "units" / f"{b['id']}.json", {str(k): v for k, v in units.items()})
            terms = {**old_terms, **{k: v for k, v in self.terms().items() if v.get("status") == "locked"}}
            _write_json(self.root / "terms.json", terms)
            meta = self.meta()
            if old_mod and not meta.get("mod"):
                # keep the module identity so the installed mod is upgraded, not duplicated
                meta["mod"] = old_mod
                _write_json(self.meta_path, meta)
            counts["removed"] = len(set(by_uid) - seen)
            report = {"from": str(src), "at": stamp, **counts}
            _write_json(self.root / "reports" / f"carried-{_now().strftime('%Y%m%dT%H%M%S')}.json", report)
        return report

    # ------------------------------------------------------------ status
    def status(self) -> dict[str, Any]:
        meta = self.meta()
        now = _now()
        per_cat: dict[str, dict[str, int]] = {}
        agents: dict[str, int] = {}
        claimed = 0
        flagged = 0
        for b in meta["batches"]:
            units = self.units(b["id"])
            done = self.done(b["id"])
            c = per_cat.setdefault(b["cat"], {"rows": 0, "done": 0, "uids": 0, "uidsDone": 0})
            c["rows"] += len(units)
            c["done"] += len(done)
            c["uids"] += sum(len(u["uids"]) for u in units.values())
            c["uidsDone"] += sum(len(units[i]["uids"]) for i in done)
            for rec in done.values():
                agents[rec["by"]] = agents.get(rec["by"], 0) + 1
                flagged += "q" in rec
            claim = _read_json(self.internal / "claims" / f"{b['id']}.json")
            claimed += bool(claim and datetime.fromisoformat(claim["expires"]) > now)
        rows = sum(c["rows"] for c in per_cat.values())
        done = sum(c["done"] for c in per_cat.values())
        return {
            "rows": rows,
            "done": done,
            "percent": round(100 * done / rows, 2) if rows else 100.0,
            "batches": len(meta["batches"]),
            "claimedBatches": claimed,
            "byCategory": {CATEGORY_LABELS.get(k, k): v for k, v in per_cat.items()},
            "byAgent": agents,
            "flagged": flagged,
            "terms": len(self.terms()),
            "skipped": meta.get("skipped", 0),
        }

    # ------------------------------------------------------------ terms
    def _term_uses(self) -> dict[str, int]:
        terms = self.terms()
        uses = {t: 0 for t in terms}
        for b in self.meta()["batches"]:
            units = self.units(b["id"])
            for i in self.done(b["id"]):
                for t in find_terms(units[i]["en"], terms):
                    uses[t] += 1
        return uses

    def terms_export(self, out: Path) -> dict[str, Any]:
        terms = self.terms()
        uses = self._term_uses()
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["英文", "目前譯法", "其他意思的譯法", "狀態", "登記者", "使用句數", "改成（留白＝不改）"])
            for en in sorted(terms, key=lambda t: (-uses.get(t, 0), t)):
                t = terms[en]
                w.writerow([en, t["zh"], "／".join(checks.term_choices(t)[1:]), t.get("status", ""), t.get("by", ""),
                            uses.get(en, 0), ""])
        return {"path": str(out), "terms": len(terms)}

    def terms_apply(self, table: Path) -> dict[str, Any]:
        changes: dict[str, str] = {}
        with table.open("r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                new = (row.get("改成（留白＝不改）") or "").strip()
                en = (row.get("英文") or "").strip()
                if en and new:
                    changes[en] = new
        if not changes:
            return {"changedTerms": 0, "changedRows": 0}
        with self.lock():
            terms = self.terms()
            unknown = sorted(set(changes) - set(terms))
            if unknown:
                raise WorkspaceError("UNKNOWN_TERM", "表中有未登記的術語：" + "、".join(unknown))
            affected = []
            for b in self.meta()["batches"]:
                units = self.units(b["id"])
                done = self.done(b["id"])
                touched = False
                for i, rec in done.items():
                    zh = rec["zh"]
                    for en_t in (x for x in find_terms(units[i]["en"], terms) if x in changes):
                        old = terms[en_t]["zh"]
                        if old in zh and old != changes[en_t]:
                            zh = zh.replace(old, changes[en_t])
                    if zh != rec["zh"]:
                        affected.append({"batch": b["id"], "id": i, "en": units[i]["en"], "before": rec["zh"], "after": zh})
                        rec["zh"] = zh
                        rec["termApplied"] = _iso(_now())
                        touched = True
                if touched:
                    _write_text(self.internal / "done" / f"{b['id']}.jsonl",
                                "".join(_dump(r) + "\n" for r in done.values()))
            for en_t, new in changes.items():
                terms[en_t] = {**terms[en_t], "zh": new, "status": "reviewed", "at": _iso(_now())}
            _write_json(self.root / "terms.json", terms)
            report = self.root / "reports" / f"terms-applied-{_now().strftime('%Y%m%dT%H%M%S')}.jsonl"
            _write_text(report, "".join(_dump(a) + "\n" for a in affected))
            return {"changedTerms": len(changes), "changedRows": len(affected), "report": str(report)}

    # ------------------------------------------------------------ build input
    def translations(self) -> dict[str, dict[str, Any]]:
        """Decoded accepted text per ContentUid, re-checked before rebuild."""
        out: dict[str, dict[str, Any]] = {}
        for b in self.meta()["batches"]:
            units = self.units(b["id"])
            for i, rec in self.done(b["id"]).items():
                u = units[i]
                enc = markup.Encoded.from_dict(u["t"], u["m"])
                texts: dict[str, str] = {}
                for zh in {rec["zh"], *(rec.get("uid") or {}).values()}:
                    decoded = markup.decode(zh, enc)
                    problems = markup.check(u["en"], decoded)
                    if problems:
                        raise WorkspaceError("STORED_TRANSLATION_INVALID", f"{b['id']} id {i}: {'；'.join(problems)}")
                    texts[zh] = decoded
                override = rec.get("uid") or {}
                for uid in u["uids"]:
                    out[uid] = {"text": texts[override.get(uid, rec["zh"])], "by": rec["by"]}
        return out


# ---------------------------------------------------------------- module helpers

def _text_errors(u: dict[str, Any], zh: str) -> list[str]:
    errors: list[str] = []
    try:
        decoded = markup.decode(zh, markup.Encoded.from_dict(u["t"], u["m"]))
        errors += markup.check(u["en"], decoded)
    except markup.MarkupError as exc:
        errors.append(str(exc))
    return errors + checks.style_problems(zh)


def _row(i: int, u: Unit) -> dict[str, Any]:
    row: dict[str, Any] = {"id": i, "en": u.enc.text}
    if len(u.uids) > 1:
        row["n"] = len(u.uids)
    return row


def _cost(u: Unit) -> int:
    """Upper-bound token cost of one row (speaker/branch fields included)."""
    extra = ',"sp":"' + u.sp + '"' if u.sp else ""
    extra += ',"after":999' if u.parent else ""
    return estimate_tokens(_dump(_row(999, u)) + extra) + 1


def _slices_by_category(units: list[Unit]):
    slices = group_slices(units)
    out: dict[str, list[list[Unit]]] = {}
    for s in slices:
        out.setdefault(s[0].cat, []).append(s)
    rank = {c: i for i, c in enumerate(CATEGORY_ORDER)}
    return sorted(out.items(), key=lambda kv: rank.get(kv[0], len(rank)))


def cli_command() -> str:
    """How agents should invoke this tool: this Python by full path with `-m bg3loc`.

    Not the pip-generated bg3loc.exe: that unsigned launcher can be blocked by
    Windows application control, while the signed python.exe is not. Forward
    slashes keep an unquoted path valid in PowerShell, cmd and bash alike; a path
    with spaces needs quoting, for which PowerShell (the agents' Windows shell)
    also needs the call operator."""
    import sys
    text = Path(sys.executable).as_posix()
    if " " in text:
        return f'& "{text}" -m bg3loc'
    return f"{text} -m bg3loc"


def _agent_name(agent: str) -> str:
    agent = (agent or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,40}", agent):
        raise WorkspaceError("AGENT_NAME_INVALID", "--agent 請用英數字名稱，例如 codex、claude、agy")
    return agent


def _agents_md(root: Path, style: str) -> str:
    cmd = f'{cli_command()} ai next --dir "{root}" --agent <你的名稱>'
    text = f"""# BG3 繁體中文翻譯任務（給 AI agent）

你是《博德之門 3》的繁體中文（台灣）譯者。只依本檔規則工作，不需要閱讀工具程式碼或其他檔案。

## 工作循環

1. 執行 `{cmd}`（名稱用 codex、claude、agy 等，整個過程保持同一個名稱）。
   - 回傳 `status: ok`：讀 `task` 指向的檔案。
   - `status: wait`：其他 agent 正在處理剩下的批次，稍後再試。
   - `status: done`：全部完成，停止。
2. 翻譯 task 檔裡的每一列，寫到 `return` 指向的檔案，每行一個 JSON 物件（不要加 Markdown 框）。
3. 執行回傳結果裡的 `submit` 指令。
   - `status: ok`：本批完成，回到步驟 1。
   - `status: fix`：只重翻 `retryTask` 檔裡的列（每列附 `fix` 說明錯誤），覆寫回填檔後再 submit。
4. 額度快用完或要停止時，直接停；下一個 agent 執行步驟 1 就會接續。

## 連續工作規則（最重要）

- 這是長時間的批次工作。每批 submit 通過後，**不要回報、不要總結、不要詢問是否繼續**，直接執行回傳結果裡的 `then` 指令。
- 只有在以下情況才停下來告訴使用者：`next` 回傳 `status: done`；`status: wait` 連續 3 次；或同一批連續 3 次 submit 失敗。
- 譯文直接寫進回填檔，**不要在對話中貼出譯文或 task 內容**，以免對話越來越長。
- 所有進度都存在檔案裡，你不需要記得之前翻過什麼。對話被清理或壓縮後，重新閱讀本檔，執行步驟 1 即可接續。

## 子代理模式（工具支援子代理時必須使用）

若你的工具能派出子代理（subagent／Task／Agent 工具，例如 Claude Code），為了讓主對話保持簡短，請這樣分工：

- **主代理（你）**只做派工：執行步驟 1 的 `next`；`status: ok` 時派一個**新的子代理**處理這一批，自己**不要讀 task 檔、不要翻譯**；子代理回報後立刻再執行 `next`。重複到出現上面的停止條件為止。
- 派給子代理的指示（把 `<…>` 換成 `next` 回傳的值）：

  > 閱讀 AGENTS.md 的「task 檔格式」「回填格式」「翻譯規則」「標記規則」。翻譯 `<task>` 的每一列，寫入 `<return>`，然後執行：`<submit>`。若回傳 `status: fix`，照 `retryTask` 只重翻錯誤列、覆寫回填檔後再 submit，最多 3 次。完成後只回報一行：批次、accepted、rejected、最後的 status。不要貼出譯文。

- 子代理使用與主代理相同的 agent 名稱（`submit` 指令裡已包含）。
- 工具不支援子代理時，照「工作循環」自己翻譯即可。

## task 檔格式

第一行是檔頭：`batch` 批次、`cat` 類別、`terms` 本批必須使用的術語（以「／」分隔的是同一英文詞的不同意思，例如 Bane「災禍術／班恩」＝法術／神祇，依句意擇一）、`hint` 也是一般英文單字的術語（例如 Light、Help；只有在句中當作該專有名詞時才用這個譯法，否則照一般語意翻譯，不需 noterm）、`examples` 已完成的同類譯例（照它的語氣與用字）。
其後每行一列：`id`、`en` 英文原文、`n`（若有，代表這句會套用到 n 個地方）。
同一檔中相鄰的列彼此相關（同一法術的名稱與說明、同一段對話依序排列），請參照前後列理解語境。
對話列另有：
- `sp` 說話者：只在換人時出現，之後的列沿用同一位說話者。
  - 英文名字（例如 Astarion、Shadowheart）是遊戲角色的英文原名，僅供判斷語氣；若名字出現在譯文中，照術語規則翻譯並登記。
  - 「玩家」是玩家角色說的話或可選的回答；「旁白」是敘述。
  - 「角色N」是查不到名字的角色，N 是同一段對話裡的編號（不同對話的編號不代表同一人）。
- `after`：對話分支，這句接在該 id 那一句之後（沒有 `after` 時就接在上一列之後）。
- `prev`（遊戲改版後才會出現）：這句以前的譯文 `zh`，以及當時的英文 `en`（有時沒有）。照新的 `en` 翻譯，沒有變動的部分沿用舊譯文的用字。

創角外觀選項列另有 `slot`：選項類別（髮型、鬍型、角、刺青、膚色等），只在換類別時出現，之後的列沿用。

## 回填格式

```
{{"id":1,"zh":"譯文"}}
{{"id":2,"zh":"譯文","term":{{"Mind Flayer":"奪心魔"}}}}
{{"id":3,"zh":"譯文","q":"不確定說話者是誰"}}
```

- `zh` 必填。沒有回傳的列視為尚未翻譯。
- `term`：遇到檔頭 `terms` 以外的專有名詞（人名、地名、神祇、法術、物品、組織、怪物、遊戲術語），自己決定譯法並在此登記。登記後立即生效，之後所有 agent 都必須沿用；不需要等人確認。
- `noterm`：某列出現術語的英文字，但在這裡不是那個術語時（例如一般英文單字），列出它，例如 `"noterm":["Rogue"]`。
- `q`：有疑慮時簡短說明，方便事後抽查；不會擋下這一列。

## 翻譯規則

- 台灣繁體中文用語與自然語序；全形標點（，。？！；：「」）；刪節號用「……」。
- D&D 術語依《龍與地下城》第五版（2014）繁體中文社群慣用譯法；BG3 的實際效果以英文原文為準，不補入桌遊規則。
- 已在 `terms` 中的術語一律照用。新專有名詞先查是否已登記，沒有才登記新的。
- UI 與名稱精確簡短、不加句號；敘事與對話用自然完整的句子。
- 對話依角色語氣處理；粗話、威脅保留強度；幽默、雙關先保住語意。
- 不知道說話者或性別時，用「你」與省略主詞等中性寫法，不自行假設。
- 異族語（吉斯語、卓爾語、煉獄語、龍語、哥布林語等）：已在 `terms` 的常用詞直接用中文意思（例如 ghaik「食腦雜種」）；軍階、稱號、地名照登記的音譯；其他整句或少見的詞寫成「中文意思（X語：<i>原文</i>）」，例如「死吧，蟲子！（吉斯語：<i>Hta'zith!</i>）」。不要只寫音譯。英文本身已經解釋意思的句子保留原文即可。
- 不要參考或猜測官方舊譯，重新翻譯。

## 創角外觀選項

檔頭 `cat` 是「創角外觀選項」時，每一列都是創角畫面上的一個選項名，不是一般名詞。以下是預設做法，上下文明顯不同時可以例外：

- 譯名要讓人一眼看出是哪一類選項。原名是意象式命名時，保留意象並加上類別字：
  - 髮型：頭、髮、捲、辮、髻、馬尾；鬍型：鬍、鬚；角與角冠：角、冠；刺青：紋。
  - 已經讀得出類別的（本來就是「髮髻」「辮子」這類）不必硬加。
- 字面意思依外觀判斷：cap 在髮型裡是帽形輪廓，不是船長；pixie 是一種短髮；gorgon 取的是蛇髮的意象，不是怪物。
- 顏色寫成「X色 N」，例如「藍色 1」；同一系列每個編號寫法相同。季節色是「春色、夏色、秋色、冬色」。跟人名同形的字（例如 Violet）照顏色翻。
- 左右寫「左／右」，不留 L／R；組別、款式的編號寫法統一；A／B／C 變體字母照留。
- 以角色命名的（某某的髮型），同一類用同一種格式。

## 標記規則（工具會自動檢查）

- `<t1>…</t1>`、`<t2/>`：遊戲標籤的代號。保留每個代號且數量相同，可以隨語序移動，只翻中間的文字。
- `<i>` `<b>` `<br>` `<hl>`：照原樣保留並成對使用。
- `[1]` `[2]`、`{{名稱}}`、`%s`：遊戲參數，必須全部保留，可隨語序移動。
"""
    if style.strip():
        text += "\n## 專案風格補充\n\n" + style.strip() + "\n"
    return text
