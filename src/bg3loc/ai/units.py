"""Turn aligned localization rows into translation units.

A unit is what the model sees once: one English text, possibly applied to
several ContentUids (deduplicated short strings).  Units carry a category and a
group key so that related text (one spell's name and description, one dialogue)
is placed side by side instead of repeating context per row.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable

from bg3loc.ai.markup import Encoded, encode

# Category order = translation order: names/UI first so later prose can reuse terms.
CATEGORY_ORDER = [
    "ui", "appearance", "spell", "passive", "status", "item", "stats",
    "quest", "dialogue", "bark", "short", "text", "new",
]
# Categories whose identical English is translated once.
DEDUP_CATEGORIES = {"ui", "short", "appearance"}
# Categories kept apart from the shared dedup pool: an option name such as a
# hairstyle called like a passive must not share the passive's translation.
SEPARATE_DEDUP = {"appearance"}
NAME_FIELDS = {"displayname", "name", "title", "shortname"}

_STAT_TYPES = {
    "spelldata": "spell",
    "passivedata": "passive",
    "statusdata": "status",
    "interruptdata": "spell",
    "weapon": "item",
    "armor": "item",
    "object": "item",
}

# Clearly internal strings (never shown to players as prose).
SKIP_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("voice-label", re.compile(r"<br>\s*var\s*\d+\s*$|(?:^|\s)var\s*\d+\s*$", re.IGNORECASE)),
    ("code-id", re.compile(r"^[A-Za-z0-9]+(?:_[A-Za-z0-9]+)+$")),
    ("dev-stub", re.compile(r"^\s*%%%")),
]

_SENTENCE_END = re.compile(r"[.!?…]\s*$|[.!?]\s")


@dataclass
class Unit:
    cat: str
    group: str
    order: tuple
    en: str  # raw English source
    enc: Encoded
    uids: list[str] = field(default_factory=list)
    versions: dict[str, Any] = field(default_factory=dict)
    role: str = ""  # e.g. "name" / "desc" for stats entries
    sp: str = ""  # dialogue speaker label
    parent: str = ""  # ContentUid of the line this one follows in the dialogue tree


@dataclass
class UnitSet:
    units: list[Unit]
    skipped: list[dict[str, Any]]


def skip_reason(text: str) -> str | None:
    for name, rx in SKIP_RULES:
        if rx.search(text):
            return name
    return None


def classify_mappings(records: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Reduce research mappings to one {cat, group, role, order} per ContentUid."""
    priority = {"dialogue": 0, "bark": 1, "quest": 2, "spell": 3, "passive": 3, "status": 3,
                "item": 3, "stats": 4, "ui": 5}
    best: dict[str, dict[str, Any]] = {}
    for seq, rec in enumerate(records):
        uid = str(rec.get("contentUid", ""))
        if not uid:
            continue
        mt = str(rec.get("mappingType", ""))
        meta = rec.get("metadata") or {}
        info: dict[str, Any] | None = None
        if mt == "dialog-context":
            info = {"cat": "dialogue", "group": str(meta.get("dialogUuid", "")), "role": "", "order": seq}
        elif mt == "bark-speaker" or "bark" in str(rec.get("classification", "")).casefold():
            info = {"cat": "bark", "group": str(meta.get("speaker", meta.get("dialogUuid", ""))), "role": "", "order": seq}
        elif mt == "quest-journal":
            info = {"cat": "quest", "group": str(meta.get("questId", meta.get("quest", ""))), "role": "", "order": seq}
        elif mt == "stat-reference":
            ev = (rec.get("evidence") or [{}])[0].get("properties", {})
            etype = str(ev.get("entryType", "")).casefold()
            fname = str(meta.get("fieldName", "")).casefold()
            info = {
                "cat": _STAT_TYPES.get(etype, "stats"),
                "group": str(meta.get("entryName", "")),
                "role": "name" if fname in NAME_FIELDS else "desc",
                "order": seq,
            }
        elif mt.startswith("ui-skill"):
            info = {"cat": "ui", "group": "", "role": "name", "order": seq}
        if info is None:
            continue
        cur = best.get(uid)
        if cur is None or priority[info["cat"]] < priority[cur["cat"]]:
            best[uid] = info
    return best


def _speaker_label(node: dict[str, Any], names: dict[str, str], player: set[str]) -> str:
    if str(node.get("nodeType", "")) == "TagQuestion":
        return "玩家"
    speaker = node.get("speaker") or {}
    refs = [str(x).lower() for x in speaker.get("references", [])]
    if len(refs) == 1:
        if refs[0] in player:
            return "玩家"
        if refs[0] in names:
            return names[refs[0]]
    slot = str(speaker.get("slot", ""))
    if slot == "-666":
        return "旁白"
    return f"角色{slot}" if slot not in {"", "-1"} else ""


def classify_dialogues(rows: Iterable[dict[str, Any]], names: dict[str, str] | None = None,
                       player: set[str] | None = None) -> dict[str, dict[str, Any]]:
    """Order dialogue lines by walking each dialogue tree (from `research dialogue-audit`).

    Returns per ContentUid: group (dialogue id), order (walk position), sp
    (speaker label) and parent (ContentUid of the nearest earlier spoken line).
    """
    nodes: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    node_order: dict[str, list[str]] = defaultdict(list)
    texts: dict[tuple[str, str], list[str]] = defaultdict(list)
    children: dict[tuple[str, str], list[tuple[int, str]]] = defaultdict(list)
    has_parent: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        kind = r.get("recordType")
        d = str(r.get("dialogueId", ""))
        if kind == "node":
            n = str(r["nodeId"])
            if n not in nodes[d]:
                # Keep only what labelling needs; full records are large.
                sp = r.get("speaker") or {}
                nodes[d][n] = {"nodeType": r.get("nodeType", ""),
                               "speaker": {"slot": sp.get("slot", ""), "references": sp.get("references", [])}}
                node_order[d].append(n)
        elif kind == "occurrence":
            uid = str(r["contentUid"])
            key = (d, str(r["nodeId"]))
            if uid not in texts[key]:
                texts[key].append(uid)
        elif kind == "edge" and r.get("edgeType") == "child":
            children[(d, str(r["fromNode"]))].append((int(r.get("childIndex") or 0), str(r["toNode"])))
            has_parent[d].add(str(r["toNode"]))
    out: dict[str, dict[str, Any]] = {}
    seq = 0
    for d in node_order:
        roots = [n for n in node_order[d] if n not in has_parent[d]]
        visited: set[str] = set()
        stack: list[tuple[str, str]] = [(n, "") for n in reversed(roots)]
        pending = list(reversed(node_order[d]))
        while stack or pending:
            if not stack:
                n = pending.pop()
                if n in visited:
                    continue
                stack.append((n, ""))
            n, parent_uid = stack.pop()
            if n in visited:
                continue
            visited.add(n)
            last = parent_uid
            for uid in texts.get((d, n), []):
                if uid not in out:
                    out[uid] = {"cat": "dialogue", "group": d, "role": "", "order": seq,
                                "sp": _speaker_label(nodes[d].get(n, {}), names or {}, player or set()),
                                "parent": parent_uid}
                    seq += 1
                last = uid
            for _, child in sorted(children.get((d, n), []), reverse=True):
                if child not in visited:
                    stack.append((child, last))
    return out


def merge_classes(research: dict[str, dict[str, Any]], dialogue: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Dialogue-tree placement wins for spoken lines; barks keep their category."""
    merged = dict(research)
    for uid, info in dialogue.items():
        cur = merged.get(uid)
        if cur and cur["cat"] == "bark":
            merged[uid] = {**info, "cat": "bark"}
        elif cur is None:
            merged[uid] = info
    return merged


def _fallback(en: str) -> dict[str, Any]:
    short = len(en.split()) <= 6 and not _SENTENCE_END.search(en) and "\n" not in en
    return {"cat": "short" if short else "text", "group": "", "role": "", "order": 0}


def build_units(
    aligned: Iterable[dict[str, Any]],
    source_locale: str,
    target_locale: str,
    classes: dict[str, dict[str, Any]] | None = None,
) -> UnitSet:
    classes = classes or {}
    skipped: list[dict[str, Any]] = []
    dedup: dict[tuple[str, str], Unit] = {}
    units: list[Unit] = []
    for seq, row in enumerate(aligned):
        uid = str(row["contentUid"])
        locales = row.get("locales") or {}
        src = locales.get(source_locale)
        if not src:
            continue
        en = str(src.get("text", ""))
        if not en.strip():
            continue
        reason = skip_reason(en)
        if reason:
            skipped.append({"uid": uid, "reason": reason, "en": en})
            continue
        info = classes.get(uid) or _fallback(en)
        cat = info["cat"]
        if not locales.get(target_locale):
            cat = "new"
        dedupable = cat in DEDUP_CATEGORIES or (info.get("role") == "name" and cat != "new")
        key = (cat if cat in SEPARATE_DEDUP else "", en)
        if dedupable and key in dedup:
            u = dedup[key]
            u.uids.append(uid)
            u.versions[uid] = src.get("version")
            continue
        u = Unit(
            cat=cat,
            group=str(info.get("group", "")),
            order=(str(info.get("group", "")), 0 if info.get("role") == "name" else 1, int(info.get("order", seq)), seq),
            en=en,
            enc=encode(en),
            uids=[uid],
            versions={uid: src.get("version")},
            role=str(info.get("role", "")),
            sp=str(info.get("sp", "")),
            parent=str(info.get("parent", "")),
        )
        if dedupable:
            dedup[key] = u
        units.append(u)
    rank = {c: i for i, c in enumerate(CATEGORY_ORDER)}
    units.sort(key=lambda u: (rank.get(u.cat, len(rank)), u.order))
    return UnitSet(units=units, skipped=skipped)


_TERM_PATTERNS: dict[str, re.Pattern[str]] = {}


def _term_pattern(term: str) -> re.Pattern[str]:
    pat = _TERM_PATTERNS.get(term)
    if pat is None:
        pat = _TERM_PATTERNS[term] = re.compile(r"(?<![A-Za-z])" + re.escape(term) + r"(?![A-Za-z])")
    return pat


def find_terms(text: str, terms: Iterable[str]) -> list[str]:
    """Registered English terms occurring in text (case-sensitive, whole word).

    A term that only occurs inside a longer registered term is not reported:
    in "Crown of Karsus" the term is "Crown of Karsus", not also "Crown".
    """
    spans: dict[str, list[tuple[int, int]]] = {}
    for term in terms:
        if not term:
            continue
        if term not in text:  # cheap pre-filter before the word-boundary regex
            continue
        found = [m.span() for m in _term_pattern(term).finditer(text)]
        if found:
            spans[term] = found
    out = []
    for term, own in spans.items():
        longer = [s for other, ss in spans.items() if len(other) > len(term) for s in ss]
        if any(not any(a <= s and e <= b for a, b in longer) for s, e in own):
            out.append(term)
    return out


def group_slices(units: list[Unit]) -> list[list[Unit]]:
    """Consecutive units of the same category and group stay together."""
    out: list[list[Unit]] = []
    for u in units:
        if out and out[-1][0].cat == u.cat and u.group and out[-1][0].group == u.group:
            out[-1].append(u)
        else:
            out.append([u])
    return out


def by_category(units: list[Unit]) -> dict[str, list[Unit]]:
    d: dict[str, list[Unit]] = defaultdict(list)
    for u in units:
        d[u.cat].append(u)
    return d
