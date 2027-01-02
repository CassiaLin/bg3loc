from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path

from bg3loc.ai import items
from bg3loc.ai.units import build_units
from bg3loc.ai.workspace import Workspace
from bg3loc.backends import ArchiveEntry

N1 = "h00000001g0000g0000g0000g000000000001"  # template name
D1 = "h00000002g0000g0000g0000g000000000002"  # template description
N2 = "h00000003g0000g0000g0000g000000000003"  # placed item's own name
N3 = "h00000004g0000g0000g0000g000000000004"  # child template name
B1 = "h00000005g0000g0000g0000g000000000005"  # book text
SC = "h00000006g0000g0000g0000g000000000006"  # scenery name (not an item)


def attr(aid, value=None, handle=None, typ="FixedString"):
    if handle:
        return f'<attribute id="{aid}" type="TranslatedString" handle="{handle}" version="1" />'
    return f'<attribute id="{aid}" type="{typ}" value="{value}" />'


def game_object(*attrs, book=None):
    use = ""
    if book:
        use = ('<children><node id="OnUsePeaceActions"><children><node id="Action"><children>'
               f'<node id="Attributes">{attr("BookId", book)}</node></children></node></children></node></children>')
    return f'<node id="GameObjects">{"".join(attrs)}{use}</node>'


def lsx(*nodes, region="Templates"):
    return (f'<save><region id="{region}"><node id="{region}"><children>{"".join(nodes)}'
            '</children></node></region></save>')


TEMPLATES = lsx(
    game_object(attr("MapKey", "t1"), attr("Name", "BOOK_Handbook"), attr("Type", "item"),
                attr("DisplayName", handle=N1), attr("Description", handle=D1), book="BK_Handbook"),
    game_object(attr("MapKey", "t2"), attr("Name", "BOOK_Handbook_Copy"), attr("Type", "item"),
                attr("ParentTemplateId", "t1")),
    game_object(attr("MapKey", "t3"), attr("Name", "BOOK_Handbook_Other"), attr("Type", "item"),
                attr("ParentTemplateId", "t1"), attr("DisplayName", handle=N3)),
    game_object(attr("MapKey", "s1"), attr("Name", "Rock"), attr("Type", "scenery"), attr("DisplayName", handle=SC)),
)
LEVEL = lsx(
    game_object(attr("MapKey", "p1"), attr("Name", "S_Placed_Handbook"), attr("Type", "item"),
                attr("TemplateName", "t1"), attr("DisplayName", handle=N2)),
    game_object(attr("MapKey", "p2"), attr("Name", "S_Plain"), attr("Type", "item"), attr("TemplateName", "t1")),
)
BOOKS = lsx(
    '<node id="TranslatedStringKey">' + attr("Content", handle=B1) + attr("UUID", "BK_Handbook") + '</node>',
    region="TranslatedStringKeys")


def test_item_resources():
    assert items.item_resource("Public/GustavDev/RootTemplates/_merged.lsf") == "template"
    assert items.item_resource("Mods/Gustav/Levels/BGO_Main_A/Items/_merged.lsf") == "level"
    assert items.item_resource("Mods/Gustav/Localization/Generic_Books.lsf") == "book"
    assert items.item_resource("Public/GustavDev/Localization/generated_books.lsf") == "book"
    assert items.item_resource("Mods/Gustav/Localization/Names.lsf") == ""
    assert items.item_resource("Mods/Gustav/Levels/BGO_Main_A/Characters/_merged.lsf") == ""


def test_object_and_book_records():
    recs = list(items.object_records(TEMPLATES))
    assert [r["name"] for r in recs] == ["BOOK_Handbook", "BOOK_Handbook_Copy", "BOOK_Handbook_Other"]
    assert recs[0] == {"key": "t1", "parent": None, "name": "BOOK_Handbook", "dn": N1, "desc": D1, "book": "BK_Handbook"}
    assert recs[1]["parent"] == "t1" and recs[1]["dn"] is None
    placed = list(items.object_records(LEVEL))
    assert placed[0]["parent"] == "t1" and placed[0]["dn"] == N2
    assert list(items.book_records(BOOKS)) == [("BK_Handbook", B1)]
    assert list(items.object_records("<not xml")) == []


def test_link_items_inherits_from_templates():
    links = items.link_items([("t.lsx", "template", TEMPLATES), ("l.lsx", "level", LEVEL), ("b.lsx", "book", BOOKS)])
    got = sorted((ln["name"], ln["dn"], ln["desc"], ln["book"]) for ln in links)
    assert got == sorted([
        ("BOOK_Handbook", N1, D1, B1),
        ("BOOK_Handbook_Copy", N1, D1, B1),       # everything from the parent
        ("BOOK_Handbook_Other", N3, D1, B1),      # own name, parent's description and book
        ("S_Placed_Handbook", N2, D1, B1),        # placed item renamed
        ("S_Plain", N1, D1, B1),
    ])


def test_book_title_and_same_name():
    assert items.book_title("<br><b>Flaming <i>Fist's</i> Companion</b><br><br>Welcome.") == "Flaming Fist's Companion"
    assert items.book_title("[A torn page.] <b>Not a title</b>") is None
    assert items.book_title(None) is None
    assert items.same_name("Tissue And Organ Register", "Tissue and Organ Register")
    assert items.same_name("烈焰之拳 手冊", "烈焰之拳手冊")
    assert not items.same_name("手冊", "指南") and not items.same_name(None, "x")


def _row(uid, en):
    return {"contentUid": uid, "locales": {"English": {"text": en, "version": 1},
                                           "ChineseTraditional": {"text": "舊譯", "version": 1}}}


def test_items_review_lists_context_and_title_mismatch(tmp_path: Path):
    aligned = [_row(N1, "Fist's Companion"), _row(N2, "Fist's Companion"), _row(D1, "A handbook for recruits."),
               _row(B1, "<b>Fist's Companion</b><br>Welcome, recruit."), _row(N3, "Old Handbook")]
    ws = Workspace(tmp_path / "ws")
    ws.create(build_units(aligned, "English", "ChineseTraditional", {}),
              source="English", target="ChineseTraditional", extra={"fingerprint": {}})
    zh = {"Fist's Companion": "烈焰之拳的同伴", "A handbook for recruits.": "新兵手冊。",
          "<b>Fist's Companion</b><br>Welcome, recruit.": "<b>烈焰之拳手冊</b><br>歡迎你，新兵。", "Old Handbook": "舊手冊"}
    while True:
        got = ws.next("claude")
        if got.get("status") != "ok" or not got.get("task"):
            break
        lines = Path(got["task"]).read_text(encoding="utf-8").splitlines()
        rows = [json.loads(x) for x in lines[1:]]
        ret = ws.root / "returns" / f"{got['batch']}.jsonl"
        ret.parent.mkdir(parents=True, exist_ok=True)
        ret.write_text("\n".join(json.dumps({"id": r["id"], "zh": zh[r["en"]]}, ensure_ascii=False) for r in rows),
                       encoding="utf-8")
        assert ws.submit(ret, "claude")["status"] == "ok"
    links = [{"name": "BOOK_A", "dn": N1, "desc": D1, "book": B1},
             {"name": "S_B", "dn": N2, "desc": D1, "book": B1},
             {"name": "BOOK_C", "dn": N3, "desc": None, "book": None},
             {"name": "Gone", "dn": "hffffffffg0000g0000g0000g000000000000", "desc": D1, "book": None}]
    review = ws.items_review(links)
    assert [(r["en"], r.get("titleMismatch")) for r in review] == [("Fist's Companion", True), ("Old Handbook", None)]
    top = review[0]
    assert top["zh"] == "烈焰之拳的同伴" and len(top["items"]) == 1
    item = top["items"][0]
    assert item["names"] == ["BOOK_A", "S_B"]
    assert item["desc"]["zh"] == "新兵手冊。"
    assert item["book"]["title"] == {"en": "Fist's Companion", "zh": "烈焰之拳手冊"}
    assert review[1]["items"] == [{"names": ["BOOK_C"]}]
    assert [r["en"] for r in ws.items_review(links, mismatch_only=True)] == ["Fist's Companion"]


class ZipBackend:
    """PAK = zip; an .lsf "converts" to LSX by copying (the test files are LSX text)."""

    def list_archive(self, package, expression="*"):
        with zipfile.ZipFile(package) as z:
            return [ArchiveEntry(path=i.filename, size=i.file_size, crc=i.CRC) for i in z.infolist()]

    def extract_single_file(self, package, packaged_path, destination):
        with zipfile.ZipFile(package) as z:
            Path(destination).write_bytes(z.read(packaged_path))

    def convert_resource(self, source, destination):
        shutil.copyfile(source, destination)


def _pak(path: Path, files: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)


def test_read_item_links_from_paks_with_patch_override(tmp_path: Path):
    data = tmp_path / "Data"
    stale = TEMPLATES.replace(D1, "h00000009g0000g0000g0000g000000000009")
    _pak(data / "Gustav.pak", {"Public/GustavDev/RootTemplates/_merged.lsf": stale,
                               "Mods/Gustav/Levels/A/Items/_merged.lsf": LEVEL,
                               "Mods/Gustav/Localization/Act1_Books.lsf": BOOKS,
                               "Public/GustavDev/Stats/Generated/Data/Spell.txt": "ignored"})
    _pak(data / "Patch1.pak", {"Public/GustavDev/RootTemplates/_merged.lsf": TEMPLATES})
    found = items.discover_items(tmp_path, ZipBackend())
    assert [(p.name, kind) for p, _path, kind in found] == [
        ("Gustav.pak", "book"), ("Patch1.pak", "template"), ("Gustav.pak", "level")]
    links = items.read_item_links(tmp_path, ZipBackend())
    assert {ln["desc"] for ln in links} == {D1}  # the patch's templates win
    assert {ln["name"] for ln in links if ln["dn"] == N2} == {"S_Placed_Handbook"}
