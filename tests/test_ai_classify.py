"""Classification of localization lines straight from game data text files."""
from __future__ import annotations

from bg3loc.ai import classify

H1 = "h11111111g1111g1111g1111g111111111111"
H2 = "h22222222g2222g2222g2222g222222222222"
H3 = "h33333333g3333g3333g3333g333333333333"
H4 = "h44444444g4444g4444g4444g444444444444"

STATS = f'''new entry "Projectile_Fireball"
type "SpellData"
data "SpellType" "Projectile"
using "Projectile_Base"
data "DisplayName" "{H1};2"
data "Description" "{H2};5"

new entry "BURNING"
type "StatusData"
data "DisplayName" "{H3};1"
'''


def test_resource_kind_selects_only_needed_text_files():
    assert classify.resource_kind("Public/Shared/Stats/Generated/Data/Spell_Projectile.txt") == "stats"
    assert classify.resource_kind("Mods/GustavDev/Story/Journal/quest_prototypes.lsx") == "quest"
    assert classify.resource_kind("Mods/MainUI/GUI/Pages/MainMenu.xaml") == "ui"
    assert classify.resource_kind("Mods/Gustav/Story/DialogsBinary/Act1/x.lsf") == ""
    assert classify.resource_kind("Public/Shared/Stats/Generated/Equipment.txt") == ""


def test_stats_entries_give_category_group_and_role():
    out = classify.classify_texts([("Public/Shared/Stats/Generated/Data/Spell.txt", "stats", STATS)])
    assert out[H1] == {"cat": "spell", "group": "Projectile_Fireball", "role": "name", "order": 0}
    assert out[H2]["role"] == "desc" and out[H2]["group"] == "Projectile_Fireball"
    assert out[H3]["cat"] == "status" and out[H3]["group"] == "BURNING"


def test_type_after_data_still_applies_to_the_whole_entry():
    text = f'new entry "X"\ndata "DisplayName" "{H1};1"\ntype "PassiveData"\n'
    assert classify.classify_texts([("p", "stats", text)])[H1]["cat"] == "passive"


def test_priority_quest_over_stats_over_ui_and_first_seen_wins_ties():
    texts = [
        ("a.xaml", "ui", f'<TextBlock Text="{{Binding Source={H1}}}"/> {H4}'),
        ("s.txt", "stats", STATS),
        ("q.lsx", "quest", f'<attribute id="Description" type="TranslatedString" handle="{H2}" version="1"/>'),
        ("s2.txt", "stats", f'new entry "Other"\ntype "PassiveData"\ndata "DisplayName" "{H3};1"\n'),
    ]
    out = classify.classify_texts(texts)
    assert out[H1]["cat"] == "spell"  # stats beats ui
    assert out[H2]["cat"] == "quest"  # quest beats stats
    assert out[H3]["group"] == "BURNING"  # same rank: first seen stays
    assert out[H4] == {"cat": "ui", "group": "", "role": "name", "order": 1}


def test_barks_come_from_point_and_click_dialogues_and_outrank_the_rest():
    base = "Gustav.pak/Mods/Gustav/Story/DialogsBinary/"
    rows = [
        {"recordType": "occurrence", "contentUid": H1,
         "provenance": {"sourceResource": base + "Global/BG_PointAndClick/GLO_BG_PointNClick_Gale_NarrativeArc_Start.lsf"}},
        {"recordType": "occurrence", "contentUid": H2,
         "provenance": {"sourceResource": base + "Act1/Camp/CAMP_Gale.lsf"}},
        {"recordType": "node", "nodeId": "n"},
    ]
    barks = classify.bark_uids(rows)
    assert barks == {H1}
    classes = classify.classify_texts([("s.txt", "stats", STATS)])
    classify.mark_barks(classes, barks)
    assert classes[H1]["cat"] == "bark" and classes[H2]["cat"] == "spell"


CC_VISUALS = f'''<?xml version="1.0" encoding="utf-8"?>
<save>
    <region id="CharacterCreationAppearanceVisuals">
        <node id="root">
            <children>
                <node id="CharacterCreationAppearanceVisual">
                    <attribute id="DisplayName" type="TranslatedString" handle="{H1}" version="1"/>
                    <attribute id="SlotName" type="FixedString" value="Hair"/>
                </node>
                <node id="CharacterCreationAppearanceVisual">
                    <attribute id="DisplayName" type="TranslatedString" handle="{H2}" version="1"/>
                    <attribute id="SlotName" type="FixedString" value="Horns"/>
                </node>
            </children>
        </node>
    </region>
</save>'''
CC_MATERIALS = f'''<save><region id="CharacterCreationAppearanceMaterials"><node id="root"><children>
<node id="CharacterCreationAppearanceMaterial">
<attribute id="DisplayName" type="TranslatedString" handle="{H3}" version="1"/>
<attribute id="MaterialType" type="FixedString" value="Tattoo"/>
</node></children></node></region></save>'''
CC_COLOURS = f'''<save><region id="CharacterCreationSkinColors"><node id="root"><children>
<node id="CharacterCreationSkinColor">
<attribute id="DisplayName" type="TranslatedString" handle="{H4}" version="1"/>
</node></children></node></region></save>'''


def test_character_creation_files_are_appearance_resources():
    assert classify.resource_kind("Public/Shared/CharacterCreation/CharacterCreationAppearanceVisuals.lsx") == "appearance"
    assert classify.resource_kind("Public/SharedDev/CharacterCreationPresets/CharacterCreationSkinColors.lsx") == "appearance"
    assert classify.resource_kind("Public/Shared/CharacterCreation/Generated/CCIcons.lsx") == ""


def test_appearance_options_get_their_slot():
    out = classify.classify_texts([
        ("v.lsx", "appearance", CC_VISUALS), ("m.lsx", "appearance", CC_MATERIALS),
        ("c.lsx", "appearance", CC_COLOURS), ("bad.lsx", "appearance", "<not xml"),
    ])
    assert {u: (c["cat"], c["group"], c["role"]) for u, c in out.items()} == {
        H1: ("appearance", "Hair", "name"), H2: ("appearance", "Horns", "name"),
        H3: ("appearance", "Tattoo", "name"), H4: ("appearance", "SkinColor", "name"),
    }


def test_appearance_outranks_stats_and_ui():
    out = classify.classify_texts([("s.txt", "stats", STATS), ("v.lsx", "appearance", CC_VISUALS)])
    assert out[H1]["cat"] == "appearance" and out[H2]["cat"] == "appearance"
