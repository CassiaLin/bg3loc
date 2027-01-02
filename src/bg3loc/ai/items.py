"""Link item names to their descriptions and book texts, from the game's data.

An item name is a short string with no context in the language file, but the
game ties it to other text:

- item templates (``Public/*/RootTemplates/_merged.lsf``) and items placed in
  levels (``Mods/*/Levels/*/Items/_merged.lsf``) carry a ``DisplayName`` and a
  ``Description`` handle; readable items also carry a ``BookId``;
- book tables (``Localization/*book*.lsf``) map each ``BookId`` (the
  ``TranslatedStringKey`` UUID) to the handle of the book's text.

Fields an item node leaves out come from the template it points to
(``ParentTemplateId`` for templates, ``TemplateName`` for placed items).
Everything is read-only.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

from bg3loc.ai.classify import HANDLE, read_texts

_TEMPLATES = re.compile(r"^public/[^/]+/roottemplates/_merged\.ls[fx]$")
_LEVEL_ITEMS = re.compile(r"^mods/[^/]+/levels/[^/]+/items/_merged\.ls[fx]$")
_BOOKS = re.compile(r"^(mods|public)/[^/]+/localization/[^/]*book[^/]*\.ls[fx]$")
_FIELDS = ("dn", "desc", "book")


def item_resource(path: str) -> str:
    low = path.replace("\\", "/").lower()
    if _TEMPLATES.match(low):
        return "template"
    if _LEVEL_ITEMS.match(low):
        return "level"
    if _BOOKS.match(low):
        return "book"
    return ""


def _precedence(package: Path) -> tuple[int, str]:
    # Patch archives override the base ones.
    name = package.name.lower()
    return (1 if name.startswith("patch") else 0, name)


def discover_items(game: Path, backend) -> list[tuple[Path, str, str]]:
    """(package, internal path, kind) of every template, level-item and book
    table; when several packages hold the same path, the overriding one wins."""
    best: dict[str, tuple[Path, str, str]] = {}
    for package in sorted((game / "Data").glob("*.pak")):
        try:
            entries = backend.list_archive(package)
        except Exception:
            continue  # multipart continuations are read through their base archive
        for e in entries:
            path = e.path.replace("\\", "/")
            kind = item_resource(path)
            if not kind:
                continue
            cur = best.get(path.lower())
            if cur is None or _precedence(package) >= _precedence(cur[0]):
                best[path.lower()] = (package, path, kind)
    order = {"book": 0, "template": 1, "level": 2}
    return sorted(best.values(), key=lambda f: (order[f[2]], f[1].lower()))


def _handle(attrs: dict[str, ET.Element], key: str) -> str | None:
    a = attrs.get(key)
    h = a.get("handle", "") if a is not None else ""
    return h if HANDLE.fullmatch(h) else None


def object_records(text: str) -> Iterator[dict[str, Any]]:
    """One record per item node: {key, parent, name, dn, desc, book}. Missing
    fields are None; `parent` is the template the node inherits from."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return
    for node in root.iter("node"):
        if node.get("id") != "GameObjects":
            continue
        attrs = {a.get("id"): a for a in node.findall("attribute")}
        kind = attrs.get("Type")
        if kind is None or kind.get("value") != "item":
            continue
        book = next((a.get("value") for a in node.iter("attribute")
                     if a.get("id") == "BookId" and a.get("value")), None)
        parent = attrs.get("ParentTemplateId") if "ParentTemplateId" in attrs else attrs.get("TemplateName")
        yield {
            "key": attrs["MapKey"].get("value", "") if "MapKey" in attrs else "",
            "parent": parent.get("value") or None if parent is not None else None,
            "name": attrs["Name"].get("value", "") if "Name" in attrs else "",
            "dn": _handle(attrs, "DisplayName"),
            "desc": _handle(attrs, "Description"),
            "book": book,
        }


def book_records(text: str) -> Iterator[tuple[str, str]]:
    """(BookId, ContentUid) of every entry in a book table."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return
    for node in root.iter("node"):
        if node.get("id") != "TranslatedStringKey":
            continue
        attrs = {a.get("id"): a for a in node.findall("attribute")}
        uid = _handle(attrs, "Content")
        key = attrs["UUID"].get("value") if "UUID" in attrs else None
        if uid and key:
            yield key, uid


def link_items(texts: Iterable[tuple[str, str, str]]) -> list[dict[str, Any]]:
    """From (path, kind, text) triples, one {name, dn, desc, book} per item node
    that has a display name (after inheritance); `book` is the ContentUid of the
    book text, resolved through the book tables."""
    templates: dict[str, dict[str, Any]] = {}
    placed: list[dict[str, Any]] = []
    books: dict[str, str] = {}
    for _path, kind, text in texts:
        if kind == "book":
            books.update(book_records(text))
        elif kind == "template":
            for r in object_records(text):
                if r["key"]:
                    templates[r["key"]] = r
        elif kind == "level":
            placed.extend(object_records(text))

    def field(rec: dict[str, Any], key: str) -> Any:
        seen = set()
        while rec is not None and rec.get(key) is None and rec.get("parent") and rec["parent"] not in seen:
            seen.add(rec["parent"])
            rec = templates.get(rec["parent"])
        return rec.get(key) if rec is not None else None

    out = []
    for rec in [*templates.values(), *placed]:
        dn = field(rec, "dn")
        if not dn:
            continue
        book_id = field(rec, "book")
        out.append({"name": rec["name"] or (templates.get(rec["parent"] or "") or {}).get("name", ""),
                    "dn": dn, "desc": field(rec, "desc"), "book": books.get(book_id) if book_id else None})
    return out


def read_item_links(game: Path, backend, log: Callable[[str], None] = lambda m: None) -> list[dict[str, Any]]:
    resources = discover_items(game, backend)
    log(f"讀取 {len(resources)} 個遊戲資料檔（物品模板、關卡物品、書本內文表）……")
    return link_items(read_texts(game, backend, resources, log))


_TITLE = re.compile(r"^(?:\s|<br\s*/?>)*<b>(.*?)</b>", re.I | re.S)
_TAGS = re.compile(r"<[^>]+>")


def book_title(text: str | None) -> str | None:
    """The bold title a book text opens with, if any."""
    m = _TITLE.match(text or "")
    return _TAGS.sub("", m.group(1)).strip() if m else None


def same_name(a: str | None, b: str | None) -> bool:
    norm = lambda s: re.sub(r"[\s'’\"“”]+", "", s or "").casefold()
    return bool(a and b) and norm(a) == norm(b)
