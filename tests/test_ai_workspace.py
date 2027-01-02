from __future__ import annotations

import json
from pathlib import Path

import pytest

from bg3loc.ai import markup
from bg3loc.ai.units import build_units, classify_mappings
from bg3loc.ai.workspace import Workspace, WorkspaceError


def row(uid, en, zh="舊譯"):
    loc = {"English": {"text": en, "version": 1}}
    if zh is not None:
        loc["ChineseTraditional"] = {"text": zh, "version": 1}
    return {"contentUid": uid, "locales": loc}


ALIGNED = [
    row("h1", "Fireball"),
    row("h2", "Hurl a flame. Targets make a <LSTag Tooltip=\"DexteritySavingThrow\">Dexterity Saving Throw</LSTag> for [1]."),
    row("h3", "Attack"),
    row("h4", "Attack"),
    row("h5", "DisagreeClosed<br>var 3"),
    row("h6", "AiHint_Mage"),
    row("h7", "Is that a <i>femur?</i>"),
    row("h8", "A line nobody translated.", zh=None),
]

MAPPINGS = [
    {"contentUid": "h1", "mappingType": "stat-reference", "metadata": {"entryName": "Projectile_Fireball", "fieldName": "DisplayName"},
     "evidence": [{"properties": {"entryType": "SpellData"}}]},
    {"contentUid": "h2", "mappingType": "stat-reference", "metadata": {"entryName": "Projectile_Fireball", "fieldName": "Description"},
     "evidence": [{"properties": {"entryType": "SpellData"}}]},
    {"contentUid": "h7", "mappingType": "dialog-context", "metadata": {"dialogUuid": "d1"}},
]


def make(tmp_path: Path, glossary=None, budget=6000) -> Workspace:
    us = build_units(ALIGNED, "English", "ChineseTraditional", classify_mappings(MAPPINGS))
    ws = Workspace(tmp_path / "ws")
    ws.create(us, source="English", target="ChineseTraditional", extra={"fingerprint": {}}, budget=budget, glossary=glossary)
    return ws


def write_return(ws: Workspace, batch: str, rows) -> Path:
    p = ws.root / "returns" / f"{batch}.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    return p


def task_rows(result):
    lines = Path(result["task"]).read_text(encoding="utf-8").splitlines()
    return json.loads(lines[0]), [json.loads(x) for x in lines[1:]]


# ------------------------------------------------------------------ markup

def test_lstag_placeholder_roundtrip():
    src = 'Make a <LSTag Type="Status" Tooltip="PRONE">Prone</LSTag> check <LSTag Type="Spell" Info="X"/> now.'
    enc = markup.encode(src)
    assert enc.text == "Make a <t1>Prone</t1> check <t2/> now."
    zh = "現在<t2/>進行<t1>倒地</t1>檢定。"
    decoded = markup.decode(zh, enc)
    assert '<LSTag Type="Status" Tooltip="PRONE">倒地</LSTag>' in decoded
    assert '<LSTag Type="Spell" Info="X"/>' in decoded
    assert markup.check(src, decoded) == []


@pytest.mark.parametrize("bad", ["沒有標記", "<t1>倒地</t1><t1>重複</t1>", "<t1>倒地", "<t3>多的</t3>"])
def test_placeholder_errors(bad):
    enc = markup.encode('<LSTag Tooltip="PRONE">Prone</LSTag>')
    with pytest.raises(markup.MarkupError):
        markup.decode(bad, enc)


def test_check_detects_lost_tags_and_params():
    assert markup.check("Is that a <i>femur?</i>", "那是股骨嗎？")
    assert markup.check("Speed: [1]/[2]", "速度：[1]")
    assert markup.check("Speed: [1]/[2]", "速度：[2]/[1]") == []


# ------------------------------------------------------------------ units

def test_units_skip_dedup_category_and_order():
    us = build_units(ALIGNED, "English", "ChineseTraditional", classify_mappings(MAPPINGS))
    assert {s["reason"] for s in us.skipped} == {"voice-label", "code-id"}
    cats = [u.cat for u in us.units]
    # spell before short strings before dialogue; untranslated rows last
    assert cats == ["spell", "spell", "dialogue", "short", "new"]
    attack = next(u for u in us.units if u.en == "Attack")
    assert attack.uids == ["h3", "h4"]
    spell = [u for u in us.units if u.cat == "spell"]
    assert [u.role for u in spell] == ["name", "desc"]


# ------------------------------------------------------------------ workspace flow

def test_full_agent_loop(tmp_path):
    ws = make(tmp_path)
    assert (ws.root / "AGENTS.md").is_file() and (ws.root / "CLAUDE.md").is_file()
    first = ws.next("codex")
    assert first["status"] == "ok" and first["batch"] == "spell-0001"
    header, rows = task_rows(first)
    assert header["batch"] == "spell-0001"
    assert rows[1]["en"].count("<t1>") == 1 and "LSTag" not in rows[1]["en"]
    ret = write_return(ws, "spell-0001", [
        {"id": 1, "zh": "火球術", "term": {"Fireball": "火球術"}},
        {"id": 2, "zh": "擲出火焰。目標進行<t1>敏捷豁免檢定</t1>，承受 [1]。"},
    ])
    res = ws.submit(ret, "codex")
    assert res["status"] == "ok" and res["accepted"] == 2 and res["pending"] == 0
    assert ws.terms()["Fireball"]["status"] == "provisional"
    out = ws.translations()
    assert out["h1"]["text"] == "火球術"
    assert '<LSTag Tooltip="DexteritySavingThrow">敏捷豁免檢定</LSTag>' in out["h2"]["text"]
    # a different agent continues with the next batch
    second = ws.next("claude")
    assert second["batch"] != "spell-0001"


def test_rejected_rows_get_retry_task(tmp_path):
    ws = make(tmp_path)
    ws.next("codex")
    ret = write_return(ws, "spell-0001", [
        {"id": 1, "zh": "火球術"},
        {"id": 2, "zh": "擲出火焰, 目標進行敏捷豁免檢定..."},
    ])
    res = ws.submit(ret, "codex")
    assert res["status"] == "fix" and res["accepted"] == 1 and res["rejected"] == 1
    errs = res["errors"][0]["errors"]
    assert any("<t1>" in e for e in errs)
    assert any("半形" in e for e in errs) and any("……" in e for e in errs)
    _, retry = task_rows({"task": res["retryTask"]})
    assert [r["id"] for r in retry] == [2] and retry[0]["fix"]


def test_terms_first_wins_and_are_enforced(tmp_path):
    ws = make(tmp_path)
    ws.next("codex")
    ws.submit(write_return(ws, "spell-0001", [{"id": 1, "zh": "火球術", "term": {"Fireball": "火球術"}}]), "codex")
    # same term with a different translation is refused
    res = ws.submit(write_return(ws, "spell-0001", [
        {"id": 2, "zh": "<t1>敏捷豁免</t1>[1]。", "term": {"Fireball": "火焰球"}}]), "claude")
    assert res["rejected"] == 1 and "已登記" in res["errors"][0]["errors"][0]


def test_locked_glossary_term_enforced_with_noterm_escape(tmp_path):
    ws = make(tmp_path, glossary={"Attack": "攻擊"})
    for _ in range(3):
        r = ws.next("codex")
        if r["batch"].startswith("short"):
            break
        _, rows = task_rows(r)
        ws.submit(write_return(ws, r["batch"], [{"id": x["id"], "zh": "<t1>文</t1>[1]" if "<t1>" in x["en"] else ("那是<i>股骨嗎？</i>" if "<i>" in x["en"] else "字")} for x in rows]), "codex")
    header, rows = task_rows(r)
    assert header["terms"] == {"Attack": "攻擊"}
    bad = ws.submit(write_return(ws, r["batch"], [{"id": 1, "zh": "打"}]), "codex")
    assert bad["rejected"] == 1
    ok = ws.submit(write_return(ws, r["batch"], [{"id": 1, "zh": "打", "noterm": ["Attack"]}]), "codex")
    assert ok["accepted"] == 1


def test_claims_split_agents_and_expire(tmp_path):
    ws = make(tmp_path, budget=1)  # one row per batch
    a = ws.next("codex")
    b = ws.next("claude")
    assert a["batch"] != b["batch"]
    assert ws.next("codex")["batch"] == a["batch"]  # resumes own claim
    claim = ws.internal / "claims" / f"{a['batch']}.json"
    data = json.loads(claim.read_text(encoding="utf-8"))
    data["expires"] = "2000-01-01T00:00:00+00:00"
    claim.write_text(json.dumps(data), encoding="utf-8")
    assert ws.next("agy")["batch"] == a["batch"]  # expired claim released


def test_terms_review_apply(tmp_path):
    ws = make(tmp_path)
    ws.next("codex")
    ws.submit(write_return(ws, "spell-0001", [
        {"id": 1, "zh": "火球術", "term": {"Fireball": "火球術"}},
        {"id": 2, "zh": "<t1>敏捷豁免</t1>[1]。"}]), "codex")
    table = tmp_path / "review.csv"
    ws.terms_export(table)
    text = table.read_text(encoding="utf-8-sig").splitlines()
    assert text[1].startswith("Fireball,火球術,,provisional,codex,1,")
    table.write_text(text[0] + "\n" + text[1] + "火焰彈\n", encoding="utf-8-sig")
    res = ws.terms_apply(table)
    assert res["changedRows"] == 1
    assert ws.translations()["h1"]["text"] == "火焰彈"
    assert ws.terms()["Fireball"]["zh"] == "火焰彈"


def test_status_and_unknown_batch(tmp_path):
    ws = make(tmp_path)
    st = ws.status()
    assert st["rows"] == 5 and st["done"] == 0 and st["skipped"] == 2
    with pytest.raises(WorkspaceError):
        ws.submit(write_return(ws, "nope-0001", [{"id": 1, "zh": "x"}]), "codex")


def test_create_refuses_existing_folder(tmp_path):
    (tmp_path / "ws").mkdir()
    (tmp_path / "ws" / "x").write_text("x")
    with pytest.raises(WorkspaceError):
        make(tmp_path)


def test_create_allows_staged_internal_work(tmp_path):
    (tmp_path / "ws" / "_bg3loc" / "work").mkdir(parents=True)
    ws = make(tmp_path)
    assert ws.meta()["units"] == 5
    with pytest.raises(WorkspaceError):
        make(tmp_path)


def test_dialogue_tree_order_speaker_and_branch(tmp_path):
    from bg3loc.ai.units import classify_dialogues, merge_classes
    D = "dlg"
    recs = [
        {"recordType": "node", "dialogueId": D, "nodeId": "a", "nodeType": "TagGreeting", "speaker": {"slot": "0"}},
        {"recordType": "node", "dialogueId": D, "nodeId": "q1", "nodeType": "TagQuestion", "speaker": {"slot": ""}},
        {"recordType": "node", "dialogueId": D, "nodeId": "q2", "nodeType": "TagQuestion", "speaker": {"slot": ""}},
        {"recordType": "node", "dialogueId": D, "nodeId": "r1", "nodeType": "TagAnswer", "speaker": {"slot": "0"}},
        {"recordType": "occurrence", "dialogueId": D, "nodeId": "r1", "contentUid": "u_r1"},
        {"recordType": "occurrence", "dialogueId": D, "nodeId": "a", "contentUid": "u_a"},
        {"recordType": "occurrence", "dialogueId": D, "nodeId": "q1", "contentUid": "u_q1"},
        {"recordType": "occurrence", "dialogueId": D, "nodeId": "q2", "contentUid": "u_q2"},
        {"recordType": "edge", "dialogueId": D, "fromNode": "a", "toNode": "q1", "edgeType": "child", "childIndex": 0},
        {"recordType": "edge", "dialogueId": D, "fromNode": "a", "toNode": "q2", "edgeType": "child", "childIndex": 1},
        {"recordType": "edge", "dialogueId": D, "fromNode": "q1", "toNode": "r1", "edgeType": "child", "childIndex": 0},
    ]
    cl = classify_dialogues(recs)
    order = sorted(cl, key=lambda u: cl[u]["order"])
    assert order == ["u_a", "u_q1", "u_r1", "u_q2"]  # depth-first by child index
    assert cl["u_q1"]["sp"] == "玩家" and cl["u_a"]["sp"] == "角色0"
    assert cl["u_q2"]["parent"] == "u_a"
    aligned = [row(u, t) for u, t in (("u_a", "Hello."), ("u_q1", "Who are you?"), ("u_q2", "Goodbye."), ("u_r1", "A friend."))]
    us = build_units(aligned, "English", "ChineseTraditional", merge_classes({}, cl))
    ws = Workspace(tmp_path / "ws")
    ws.create(us, source="English", target="ChineseTraditional", extra={"fingerprint": {}})
    _, rows = task_rows(ws.next("codex"))
    assert [r["en"] for r in rows] == ["Hello.", "Who are you?", "A friend.", "Goodbye."]
    assert rows[0]["sp"] == "角色0" and rows[1]["sp"] == "玩家" and rows[2]["sp"] == "角色0"
    assert "after" not in rows[1] and rows[3]["after"] == 1 and rows[3].get("sp") == "玩家"


def test_speaker_objects_names_and_player_detection():
    from bg3loc.ai.speakers import collect_objects, detect_player, resolve_names
    from bg3loc.ai.units import classify_dialogues
    T = "11111111-1111-1111-1111-111111111111"   # root template with a name
    C = "22222222-2222-2222-2222-222222222222"   # level character inheriting it
    P = "33333333-3333-3333-3333-333333333333"   # unnamed player placeholder
    data = {"save": {"regions": {"Templates": {"GameObjects": [
        {"MapKey": {"type": "FixedString", "value": T}, "DisplayName": {"type": "TranslatedString", "handle": "hName", "version": 1}},
        {"MapKey": {"type": "FixedString", "value": C}, "TemplateName": {"type": "FixedString", "value": T}},
    ]}}}}
    table = {}
    for uid, h, parent in collect_objects(data):
        table[uid] = {"h": h, "p": parent}
    names = resolve_names(table, {"hName": "Astarion"})
    assert names == {T: "Astarion", C: "Astarion"}
    nodes = [{"recordType": "node", "dialogueId": "d", "nodeId": f"n{i}", "nodeType": "TagQuestion",
              "speaker": {"slot": "1", "references": [P]}} for i in range(3)]
    nodes.append({"recordType": "node", "dialogueId": "d", "nodeId": "a", "nodeType": "TagAnswer",
                  "speaker": {"slot": "1", "references": [P]}})
    nodes.append({"recordType": "node", "dialogueId": "d", "nodeId": "b", "nodeType": "TagAnswer",
                  "speaker": {"slot": "0", "references": [C]}})
    player = detect_player(nodes, names, min_nodes=2)
    assert player == {P}
    occ = [{"recordType": "occurrence", "dialogueId": "d", "nodeId": "a", "contentUid": "ua"},
           {"recordType": "occurrence", "dialogueId": "d", "nodeId": "b", "contentUid": "ub"}]
    cl = classify_dialogues(nodes + occ, names, player)
    assert cl["ua"]["sp"] == "玩家" and cl["ub"]["sp"] == "Astarion"


def test_next_category_filter(tmp_path):
    ws = make(tmp_path)
    r = ws.next("codex", category="dialogue")
    assert r["batch"].startswith("dialogue-")
    assert ws.next("codex", category="nope")["status"] == "done"


def test_workspace_path_with_dot_folder_is_refused(tmp_path):
    from bg3loc.ai.pipeline import check_workspace_path
    check_workspace_path(tmp_path / "ok" / "ws")
    with pytest.raises(WorkspaceError):
        check_workspace_path(tmp_path / ".hidden" / "ws")


def test_submit_tells_agent_to_continue_and_docs_regenerate(tmp_path):
    ws = make(tmp_path)
    r = ws.next("codex")
    assert "submit" in r and r["message"]
    _, rows = task_rows(r)
    res = ws.submit(write_return(ws, r["batch"], [
        {"id": 1, "zh": "火球術"}, {"id": 2, "zh": "<t1>敏捷豁免</t1>[1]。"}]), "codex")
    assert "ai next" in res["then"] and "--agent codex" in res["then"]
    (ws.root / "AGENTS.md").write_text("old", encoding="utf-8")
    ws.write_docs()
    assert "連續工作規則" in (ws.root / "AGENTS.md").read_text(encoding="utf-8")


class FakeBackend:
    """Stands in for Divine: LOCA conversion copies XML, packages are folder copies."""

    def convert_loca(self, source, destination):
        import shutil
        Path(destination).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)

    def create_package(self, source_dir, destination):
        import zipfile
        with zipfile.ZipFile(destination, "w") as z:
            for p in Path(source_dir).rglob("*"):
                if p.is_file():
                    z.write(p, p.relative_to(source_dir).as_posix())

    def list_archive(self, package, expression="*"):
        import zipfile
        from types import SimpleNamespace
        with zipfile.ZipFile(package) as z:
            return [SimpleNamespace(path=n) for n in z.namelist()]


def test_failed_mod_build_does_not_use_up_a_build_number(tmp_path):
    from bg3loc.ai.modpak import build_mod
    ws = make(tmp_path)
    build = tmp_path / "build" / "materials" / "basic"
    build.mkdir(parents=True)
    rows = [{"ContentUid": u, "SourceVersion": 1, "TargetVersion": 3} for u in ("h1", "h2")]
    (build / "001.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    meta = ws.meta()
    meta["buildManifest"] = str(tmp_path / "build" / "build-manifest.json")
    (ws.internal / "workspace.json").write_text(json.dumps(meta), encoding="utf-8")
    ws.next("codex")
    ws.submit(write_return(ws, "spell-0001", [{"id": 1, "zh": "火球術"}, {"id": 2, "zh": "<t1>敏捷豁免</t1>[1]。"}]), "codex")

    class BrokenBackend(FakeBackend):
        def create_package(self, source, package):
            raise WorkspaceError("BACKEND_UNAVAILABLE", "broken")

    r1 = build_mod(ws.root, tmp_path / "out1", backend=FakeBackend(), log=lambda m: None)
    with pytest.raises(WorkspaceError):
        build_mod(ws.root, tmp_path / "out2", backend=BrokenBackend(), log=lambda m: None)
    r2 = build_mod(ws.root, tmp_path / "out3", backend=FakeBackend(), log=lambda m: None)
    assert r1["module"]["version"] == "1.0.0.1" and r2["module"]["version"] == "1.0.0.2"
    assert r1["module"]["uuid"] == r2["module"]["uuid"]


def test_mod_pak_contains_only_our_lines_and_stable_identity(tmp_path):
    import zipfile
    from bg3loc.ai.modpak import build_mod, version64
    ws = make(tmp_path)
    build = tmp_path / "build" / "materials" / "basic"
    build.mkdir(parents=True)
    rows = [{"ContentUid": u, "SourceVersion": 1, "TargetVersion": 3} for u in ("h1", "h2")]
    (build / "001.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    meta = ws.meta()
    meta["buildManifest"] = str(tmp_path / "build" / "build-manifest.json")
    (ws.internal / "workspace.json").write_text(json.dumps(meta), encoding="utf-8")
    ws.next("codex")
    ws.submit(write_return(ws, "spell-0001", [{"id": 1, "zh": "火球術"}, {"id": 2, "zh": "<t1>敏捷豁免</t1>[1]。"}]), "codex")
    r1 = build_mod(ws.root, tmp_path / "out1", backend=FakeBackend(), log=lambda m: None)
    r2 = build_mod(ws.root, tmp_path / "out2", backend=FakeBackend(), log=lambda m: None)
    assert r1["lines"] == 2 and r1["module"]["uuid"] == r2["module"]["uuid"]
    assert r1["module"]["version"] == "1.0.0.1" and r2["module"]["version"] == "1.0.0.2"
    with zipfile.ZipFile(r1["pak"]) as z:
        names = sorted(z.namelist())
        assert names == ["Localization/ChineseTraditional/bg3locretranslation.loca", "Mods/BG3LocRetranslation/meta.lsx"]
        loca = z.read(names[0]).decode("utf-8")
        assert 'contentuid="h1" version="3"' in loca and "火球術" in loca and "h3" not in loca
        meta_xml = z.read(names[1]).decode("utf-8")
        assert r1["module"]["uuid"] in meta_xml and str(version64(1, 0, 0, 1)) in meta_xml
    with pytest.raises(WorkspaceError):
        build_mod(ws.root, tmp_path / "out3", folder="bad name!", backend=FakeBackend(), log=lambda m: None)


def test_common_word_terms_are_hints_not_enforced(tmp_path):
    aligned = [row(f"c{i}", f"Carry the light number {i}.") for i in range(6)]
    aligned += [row("p1", "Light!"), row("p2", "Gale is here."), row("p3", "Gale waves.")]
    us = build_units(aligned, "English", "ChineseTraditional")
    ws = Workspace(tmp_path / "ws")
    ws.create(us, source="English", target="ChineseTraditional", extra={"fingerprint": {}},
              glossary={"Shield": "盾牌"})
    terms = ws.terms()
    terms.update({t: {"zh": z, "status": "provisional", "by": "codex"} for t, z in (("Light", "輕型"), ("Gale", "蓋爾"))})
    (ws.root / "terms.json").write_text(json.dumps(terms, ensure_ascii=False), encoding="utf-8")
    assert ws.loose_terms(["Light", "Gale"]) == {"Light"}  # 'light' is common lowercase, 'gale' is not
    assert ws.loose_terms(["Shield"]) == set()  # user glossary terms always stay enforced
    r = ws.next("codex")
    header, rows = task_rows(r)
    assert header["hint"] == {"Light": "輕型"} and header["terms"] == {"Gale": "蓋爾"}
    by_en = {x["en"]: x["id"] for x in rows}
    ok = ws.submit(write_return(ws, r["batch"], [{"id": by_en["Light!"], "zh": "點燈！"}]), "codex")
    assert ok["accepted"] == 1  # not forced to contain 輕型
    bad = ws.submit(write_return(ws, r["batch"], [{"id": by_en["Gale is here."], "zh": "他在這裡。"}]), "codex")
    assert bad["rejected"] == 1  # proper noun still enforced


def test_game_terms_capitalized_mid_sentence_stay_enforced(tmp_path):
    aligned = [row(f"a{i}", f"You have Advantage on rolls and an advantage here {i}.") for i in range(3)]
    aligned += [row(f"b{i}", f"You gain Advantage against foe {i}.") for i in range(4)]
    us = build_units(aligned, "English", "ChineseTraditional")
    ws = Workspace(tmp_path / "ws")
    ws.create(us, source="English", target="ChineseTraditional", extra={"fingerprint": {}})
    # 'advantage' lowercase 3x (<5) and 'Advantage' mid-sentence 7x -> enforced
    assert ws.loose_terms(["Advantage"]) == set()


def test_term_inside_a_longer_term_is_not_enforced_separately():
    from bg3loc.ai.checks import term_problems
    from bg3loc.ai.units import find_terms
    terms = {"Crown": {"zh": "王冠"}, "Crown of Karsus": {"zh": "卡蘇斯之冠"}}
    assert find_terms("You remember the Crown of Karsus, yes?", terms) == ["Crown of Karsus"]
    assert sorted(find_terms("The Crown of Karsus is not just a crown. The Crown!", terms)) == ["Crown", "Crown of Karsus"]
    assert term_problems("You remember the Crown of Karsus, yes?", "你記得卡蘇斯之冠，對吧？", terms, set()) == []
    assert term_problems("The Crown of Karsus. The Crown!", "卡蘇斯之冠。那頂冠！", terms, set()) != []


def test_revise_replaces_checked_rows_and_keeps_a_report(tmp_path):
    ws = make(tmp_path)
    ws.next("codex")
    ws.submit(write_return(ws, "spell-0001", [
        {"id": 1, "zh": "火球術", "term": {"Fireball": "火球術"}},
        {"id": 2, "zh": "擲出火焰。目標進行<t1>敏捷豁免檢定</t1>，承受 [1]。"},
    ]), "codex")
    fix = ws.root / "fix.jsonl"
    # a markup error rejects the whole file and changes nothing
    fix.write_text(json.dumps({"batch": "spell-0001", "id": 2, "zh": "擲出火焰，承受 [1]。"}, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    res = ws.revise(fix, "claude")
    assert res["status"] == "fix" and res["changed"] == 0
    # a stale "before" is refused
    fix.write_text(json.dumps({"batch": "spell-0001", "id": 2, "zh": "x", "before": "舊的"}, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    assert ws.revise(fix, "claude")["status"] == "fix"
    good = "拋出火焰。目標進行<t1>敏捷豁免檢定</t1>，受到 [1]。"
    fix.write_text(json.dumps({"batch": "spell-0001", "id": 2, "zh": good,
                               "before": "擲出火焰。目標進行<t1>敏捷豁免檢定</t1>，承受 [1]。"}, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    res = ws.revise(fix, "claude", note="wording")
    assert res["status"] == "ok" and res["changed"] == 1
    rec = ws.done("spell-0001")[2]
    assert rec["zh"] == good and rec["by"] == "codex" and rec["revised"]["by"] == "claude"
    assert "受到" in ws.translations()["h2"]["text"]
    assert json.loads(Path(res["report"]).read_text(encoding="utf-8"))["after"] == good
    # a term check can be waived per row with noterm, as in submit
    fix.write_text(json.dumps({"batch": "spell-0001", "id": 1, "zh": "火球"}, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    assert ws.revise(fix, "claude")["status"] == "fix"
    fix.write_text(json.dumps({"batch": "spell-0001", "id": 1, "zh": "火球", "noterm": ["Fireball"]},
                              ensure_ascii=False) + "\n", encoding="utf-8")
    assert ws.revise(fix, "claude")["status"] == "ok"


def test_revise_resolve_clears_the_q_flag_and_keeps_the_note(tmp_path):
    ws = make(tmp_path)
    ws.next("codex")
    zh2 = "擲出火焰。目標進行<t1>敏捷豁免檢定</t1>，承受 [1]。"
    ws.submit(write_return(ws, "spell-0001", [
        {"id": 1, "zh": "火球術", "term": {"Fireball": "火球術"}},
        {"id": 2, "zh": zh2, "q": "不確定語氣"},
    ]), "codex")
    assert ws.status()["flagged"] == 1
    fix = ws.root / "fix.jsonl"
    fix.write_text(json.dumps({"batch": "spell-0001", "id": 2, "zh": zh2, "resolve": True},
                              ensure_ascii=False) + "\n", encoding="utf-8")
    res = ws.revise(fix, "claude", note="checked")
    assert res["status"] == "ok" and res["changed"] == 1
    rec = ws.done("spell-0001")[2]
    assert "q" not in rec and "revised" not in rec and rec["zh"] == zh2
    assert rec["qResolved"]["q"] == "不確定語氣" and rec["qResolved"]["by"] == "claude"
    assert ws.status()["flagged"] == 0
    assert json.loads(Path(res["report"]).read_text(encoding="utf-8"))["resolved"] == "不確定語氣"
    # resolving a row without a flag changes nothing
    assert ws.revise(fix, "claude")["changed"] == 0


def test_term_with_alternative_senses_accepts_any_of_them():
    from bg3loc.ai.checks import term_label, term_problems
    terms = {"Bane": {"zh": "災禍術", "alt": ["班恩"]}, "Fireball": {"zh": "火球術"}}
    assert term_problems("Cast Bane.", "施放災禍術。", terms, set()) == []
    assert term_problems("A worshipper of Bane.", "班恩的信徒。", terms, set()) == []
    problems = term_problems("A worshipper of Bane.", "暴君的信徒。", terms, set())
    assert problems and "「災禍術」或「班恩」" in problems[0]
    assert term_label(terms["Bane"]) == "災禍術／班恩"
    assert term_label(terms["Fireball"]) == "火球術"


def test_start_pack_seeds_a_new_workspace_without_english(tmp_path):
    import gzip
    old = make(tmp_path / "a")
    old.next("codex")
    h2_en = ALIGNED[1]["locales"]["English"]["text"]
    old.submit(write_return(old, "spell-0001", [
        {"id": 1, "zh": "火球術", "term": {"Fireball": "火球術"}},
        {"id": 2, "zh": "擲出火焰。目標進行<t1>敏捷豁免檢定</t1>，承受 [1]。"},
    ]), "codex")
    old_meta = old.meta()
    old_meta["mod"] = {"uuid": "u-1", "folder": "BG3LocRetranslation", "name": "x", "build": 9}
    (old.internal / "workspace.json").write_text(json.dumps(old_meta), encoding="utf-8")
    pack = tmp_path / "start.jsonl.gz"
    res = old.export_start(pack)
    assert res["rows"] == 2 and res["terms"] >= 1
    text = gzip.open(pack, "rt", encoding="utf-8").read()
    assert "Fireball" in text  # term keys are English names, which is fine
    assert "Hurl a flame" not in text and h2_en not in text  # no English source lines
    with pytest.raises(WorkspaceError):
        old.export_start(pack)  # never overwrites
    changed = h2_en.replace("Hurl a flame.", "Hurl a great flame.")
    aligned = [ALIGNED[0], row("h2", changed), *ALIGNED[2:]]
    us = build_units(aligned, "English", "ChineseTraditional", classify_mappings(MAPPINGS))
    new = Workspace(tmp_path / "b" / "ws")
    new.create(us, source="English", target="ChineseTraditional", extra={"fingerprint": {}})
    rep = new.carry_over(pack)
    assert rep["sameUid"] == 1 and rep["changed"] == 1
    assert new.translations()["h1"]["text"] == "火球術" and "h2" not in new.translations()
    assert new.terms()["Fireball"]["zh"] == "火球術"
    assert "mod" not in new.meta()  # the player's own mod, not ours
    found = [u for b in new.meta()["batches"] for u in new.units(b["id"]).values() if "prev" in u]
    assert len(found) == 1 and "en" not in found[0]["prev"] and found[0]["prev"]["zh"].startswith("擲出火焰")
    bad = tmp_path / "bad.jsonl.gz"
    bad.write_bytes(gzip.compress(b'{"format":"other"}\n'))
    with pytest.raises(WorkspaceError):
        new.carry_over(bad)


def test_carry_over_reuses_unchanged_rows_after_a_game_update(tmp_path):
    old = make(tmp_path / "a")
    old.next("codex")
    h2_en = ALIGNED[1]["locales"]["English"]["text"]
    old.submit(write_return(old, "spell-0001", [
        {"id": 1, "zh": "火球術", "term": {"Fireball": "火球術"}},
        {"id": 2, "zh": "擲出火焰。目標進行<t1>敏捷豁免檢定</t1>，承受 [1]。"},
    ]), "codex")
    changed = h2_en.replace("Hurl a flame.", "Hurl a great flame.")
    aligned = [ALIGNED[0], row("h2", changed), row("h9", h2_en), *ALIGNED[2:]]
    us = build_units(aligned, "English", "ChineseTraditional", classify_mappings(
        MAPPINGS + [{**MAPPINGS[1], "contentUid": "h9"}]))
    new = Workspace(tmp_path / "b" / "ws")
    new.create(us, source="English", target="ChineseTraditional", extra={"fingerprint": {}})
    mod = {"uuid": "u-1", "folder": "BG3LocRetranslation", "name": "x", "build": 9}
    old_meta = old.meta()
    old_meta["mod"] = mod
    (old.internal / "workspace.json").write_text(json.dumps(old_meta), encoding="utf-8")
    rep = new.carry_over(old.root)
    assert new.meta()["mod"] == mod
    assert rep["sameUid"] == 1 and rep["sameText"] == 1 and rep["changed"] == 1
    assert new.terms()["Fireball"]["zh"] == "火球術"
    tr = new.translations()
    assert tr["h1"]["text"] == "火球術" and "h9" in tr and "h2" not in tr
    found = [u for b in new.meta()["batches"] for u in new.units(b["id"]).values() if "prev" in u]
    assert len(found) == 1 and found[0]["prev"]["zh"].startswith("擲出火焰")
    header, rows = task_rows(new.next("claude"))
    assert any(r.get("prev", {}).get("zh", "").startswith("擲出火焰") for r in rows)
    with pytest.raises(WorkspaceError):
        new.carry_over(new.root)


def _attack_row(ws: Workspace):
    for b in ws.meta()["batches"]:
        for i, u in ws.units(b["id"]).items():
            if u["en"] == "Attack":
                return b["id"], i
    raise AssertionError("no Attack row")


def test_revise_uid_override_gives_one_uid_its_own_text(tmp_path):
    ws = make(tmp_path)
    b, i = _attack_row(ws)
    ws.submit(write_return(ws, b, [{"id": i, "zh": "攻擊"}]), "codex")
    fix = ws.root / "fix.jsonl"

    def revise(**extra):
        fix.write_text(json.dumps({"batch": b, "id": i, "zh": "攻擊", **extra}, ensure_ascii=False) + "\n",
                       encoding="utf-8")
        return ws.revise(fix, "claude", note="split")

    assert revise(uid={"h9": "突襲"})["status"] == "fix"  # not one of this row's uids
    assert revise(uid={"h4": ""})["status"] == "fix"
    assert revise(uid={"h3": "a", "h4": "b"})["status"] == "fix"  # covering every uid: edit zh instead
    assert revise(uid=["h4"])["status"] == "fix"
    res = revise(uid={"h4": "突襲"})
    assert res["status"] == "ok" and res["changed"] == 1
    tr = ws.translations()
    assert tr["h3"]["text"] == "攻擊" and tr["h4"]["text"] == "突襲"
    rec = ws.done(b)[i]
    assert rec["uid"] == {"h4": "突襲"} and rec["revised"]["by"] == "claude"
    assert json.loads(Path(res["report"]).read_text(encoding="utf-8"))["uid"] == {"h4": "突襲"}
    assert revise(uid={"h4": "突襲"})["changed"] == 0
    assert revise()["changed"] == 0  # leaving uid out keeps the map
    assert "uid" in ws.done(b)[i]
    assert revise(uid={})["changed"] == 1
    assert "uid" not in ws.done(b)[i] and ws.translations()["h4"]["text"] == "攻擊"


def test_uid_override_survives_carry_over_and_start_pack(tmp_path):
    old = make(tmp_path / "a")
    b, i = _attack_row(old)
    old.submit(write_return(old, b, [{"id": i, "zh": "攻擊"}]), "codex")
    fix = old.root / "fix.jsonl"
    fix.write_text(json.dumps({"batch": b, "id": i, "zh": "攻擊", "uid": {"h4": "突襲"}}, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    assert old.revise(fix, "claude")["status"] == "ok"

    def fresh(name, aligned=ALIGNED):
        ws = Workspace(tmp_path / name / "ws")
        ws.create(build_units(aligned, "English", "ChineseTraditional", classify_mappings(MAPPINGS)),
                  source="English", target="ChineseTraditional", extra={"fingerprint": {}})
        return ws

    new = fresh("b")
    new.carry_over(old.root)
    assert new.translations()["h4"]["text"] == "突襲" and new.translations()["h3"]["text"] == "攻擊"
    pack = tmp_path / "start.jsonl.gz"
    old.export_start(pack)
    seeded = fresh("c")
    seeded.carry_over(pack)
    assert seeded.translations()["h4"]["text"] == "突襲"
    # the overridden uid is gone after the update: the override is dropped
    gone = fresh("d", [r for r in ALIGNED if r["contentUid"] != "h4"] + [row("h10", "Attack")])
    gone.carry_over(old.root)
    tr = gone.translations()
    assert tr["h3"]["text"] == "攻擊" and tr["h10"]["text"] == "攻擊"
    assert all("uid" not in rec for bb in gone.meta()["batches"] for rec in gone.done(bb["id"]).values())


def test_appearance_options_get_own_batch_slot_and_review(tmp_path):
    aligned = [row("a1", "Bardic Inspiration"), row("a2", "Bardic Inspiration"), row("a3", "Foam"),
               row("a4", "Foam"), row("a5", "Blue 1"), row("a6", "Foam")]
    classes = {
        "a1": {"cat": "passive", "group": "BardicInspiration", "role": "name", "order": 0},
        "a2": {"cat": "appearance", "group": "Hair", "role": "name", "order": 1},
        "a3": {"cat": "appearance", "group": "Hair", "role": "name", "order": 2},
        "a5": {"cat": "appearance", "group": "EyeColor", "role": "name", "order": 3},
    }
    us = build_units(aligned, "English", "ChineseTraditional", classes)
    # The hairstyle named like a passive is not merged into the passive's unit.
    assert [(u.cat, u.uids) for u in us.units if u.en == "Bardic Inspiration"] == [
        ("appearance", ["a2"]), ("passive", ["a1"])]
    ws = Workspace(tmp_path / "ws")
    ws.create(us, source="English", target="ChineseTraditional", extra={"fingerprint": {}})
    got = ws.next("claude", category="appearance")
    header, rows = task_rows(got)
    assert header["cat"] == "創角外觀選項" and "創角外觀選項" in header["note"]
    assert [(r["en"], r.get("slot")) for r in rows] == [("Blue 1", "眼睛顏色"), ("Bardic Inspiration", "髮型"), ("Foam", None)]
    assert "## 創角外觀選項" in (ws.root / "AGENTS.md").read_text(encoding="utf-8")
    ids = {r["en"]: r["id"] for r in rows}
    write_return(ws, got["batch"], [{"id": ids["Blue 1"], "zh": "藍色 1"},
                                    {"id": ids["Bardic Inspiration"], "zh": "吟遊靈感髮型"},
                                    {"id": ids["Foam"], "zh": "泡沫捲"}])
    assert ws.submit(ws.root / "returns" / f"{got['batch']}.jsonl", "claude")["status"] == "ok"
    # Review reads slots afresh: a4 turns out to be a hairstyle too, sharing a
    # not-yet-translated unit with a6, which is something else.
    review = ws.appearance_review({"a2": "Hair", "a3": "Hair", "a4": "Hair", "a5": "EyeColor"})
    assert [(r["slot"], r["en"], r["zh"], r.get("uids"), r.get("mixed")) for r in review] == [
        ("髮型", "Bardic Inspiration", "吟遊靈感髮型", None, None),
        ("髮型", "Foam", "泡沫捲", None, None),
        ("髮型", "Foam", None, ["a4"], True),
        ("眼睛顏色", "Blue 1", "藍色 1", None, None),
    ]
