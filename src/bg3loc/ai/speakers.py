"""Resolve dialogue speaker UUIDs to English character names.

Dialogue speaker lists reference characters by UUID: a level character
instance (``Mods/*/Levels|Globals/*/Characters/_merged.lsf``), a root template
(``Public/*/RootTemplates/_merged.lsf``) or an origin (``Origins.lsx``).  Each
object has a ``DisplayName`` localization handle, either directly or inherited
through ``TemplateName``.  The handle is looked up in the English language file,
so names stay in English (the agent translates and registers them as terms).
"""
from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path
from typing import Any, Callable, Iterable

RESOURCE_PATTERN = re.compile(
    r"^(Mods/[^/]+/(Levels|Globals)/[^/]+/Characters/_merged\.lsf"
    r"|Public/[^/]+/RootTemplates/_merged\.lsf"
    r"|Public/[^/]+/Origins/Origins\.lsx)$",
    re.IGNORECASE,
)
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


def _value(v: Any) -> Any:
    return v.get("value") if isinstance(v, dict) and "value" in v else v


def _handle(v: Any) -> str:
    if isinstance(v, dict) and v.get("handle"):
        h = str(v["handle"])
        return "" if h == "ls::TranslatedStringRepository::s_HandleUnknown" else h
    return ""


def collect_objects(data: Any) -> Iterable[tuple[str, str, str]]:
    """Yield (uuid, displayName handle, parent template uuid) for every game object."""
    stack = [data]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            uid = str(_value(node.get("MapKey", "")) or _value(node.get("GlobalTemplate", "")) or "")
            if uid and _UUID.match(uid):
                handle = _handle(node.get("DisplayName"))
                parent = str(_value(node.get("TemplateName", "")) or _value(node.get("ParentTemplateId", "")) or "")
                if handle or (parent and _UUID.match(parent)):
                    yield uid.lower(), handle, parent.lower() if _UUID.match(parent) else ""
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)


def discover(game: Path, backend) -> list[tuple[Path, str]]:
    found = []
    for package in sorted((game / "Data").glob("*.pak")):
        try:
            entries = backend.list_archive(package)
        except Exception:
            continue  # multipart continuations are read through their base archive
        for e in entries:
            path = e.path.replace("\\", "/")
            if RESOURCE_PATTERN.match(path):
                found.append((package, path))
    return found


def extract_speaker_table(game: Path, backend, log: Callable[[str], None] = lambda m: None) -> dict[str, dict[str, str]]:
    """uuid -> {"h": handle, "p": parent template} from the user's game files."""
    table: dict[str, dict[str, str]] = {}
    resources = discover(game, backend)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        for n, (package, path) in enumerate(resources, 1):
            raw = tmp / f"{n}{Path(path).suffix}"
            lsj = tmp / f"{n}.lsj"
            backend.extract_single_file(package, path, raw)
            backend.convert_resource(raw, lsj)
            data = json.loads(lsj.read_text(encoding="utf-8-sig"))
            for uid, handle, parent in collect_objects(data):
                cur = table.setdefault(uid, {"h": "", "p": ""})
                cur["h"] = cur["h"] or handle
                cur["p"] = cur["p"] or parent
            raw.unlink(missing_ok=True)
            lsj.unlink(missing_ok=True)
            if n % 10 == 0:
                log(f"角色資料 {n}/{len(resources)}")
    return table


PLAYER_NODE_TYPES = {"TagQuestion", "ActiveRoll", "PassiveRoll"}


def detect_player(node_rows: Iterable[dict[str, Any]], names: dict[str, str],
                  min_nodes: int = 1000, min_share: float = 0.5) -> set[str]:
    """Unnamed speaker UUIDs that mostly speak player choices/rolls are the player.

    Derived from the data instead of hard-coding a UUID, so game patches that
    change it are picked up automatically.
    """
    total: dict[str, int] = {}
    player: dict[str, int] = {}
    for r in node_rows:
        for ref in (r.get("speaker") or {}).get("references", []):
            ref = str(ref).lower()
            total[ref] = total.get(ref, 0) + 1
            if r.get("nodeType") in PLAYER_NODE_TYPES:
                player[ref] = player.get(ref, 0) + 1
    return {u for u, n in total.items()
            if u not in names and n >= min_nodes and player.get(u, 0) / n >= min_share}


def resolve_names(table: dict[str, dict[str, str]], english: dict[str, str]) -> dict[str, str]:
    """uuid -> English display name, following template inheritance."""
    names: dict[str, str] = {}
    for uid in table:
        cur, seen = uid, set()
        while cur and cur not in seen and cur in table:
            seen.add(cur)
            h = table[cur]["h"]
            if h and english.get(h, "").strip():
                names[uid] = english[h].strip()
                break
            cur = table[cur]["p"]
    return names
