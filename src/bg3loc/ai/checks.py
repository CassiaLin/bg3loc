"""Style checks applied to every returned translation (same rules for every agent)."""
from __future__ import annotations

import re

from bg3loc.ai.units import find_terms

_CJK = r"[㐀-鿿豈-﫿]"
# Half-width punctuation touching a CJK character.
_HALF_PUNCT = re.compile(rf"(?<={_CJK})[,?!;:]|[,?!;:](?={_CJK})")
_ASCII_ELLIPSIS = re.compile(r"\.\.\.|(?<!…)…(?!…)")

# Conservative Mainland-usage list; only words that are unambiguous in Taiwan UI/prose.
DEFAULT_BANNED = {
    "屏幕": "螢幕", "鼠標": "滑鼠", "視頻": "影片", "信息": "訊息", "默認": "預設",
    "菜單": "選單", "用戶": "使用者", "登錄": "登入", "服務器": "伺服器", "硬盤": "硬碟",
    "內存": "記憶體", "激活": "啟用", "質量": "品質",
}


def style_problems(zh: str, banned: dict[str, str] | None = None) -> list[str]:
    problems: list[str] = []
    if _HALF_PUNCT.search(zh):
        problems.append("中文旁邊用了半形標點，請改全形（，？！；：）")
    if _ASCII_ELLIPSIS.search(zh):
        problems.append("刪節號請用「……」")
    for word, better in (banned if banned is not None else DEFAULT_BANNED).items():
        if word in zh:
            problems.append(f"「{word}」不是台灣用語，請用「{better}」")
    return problems


def term_choices(entry: dict) -> list[str]:
    """Accepted translations of one term: its main `zh`, then any `alt` senses
    (e.g. Bane = 災禍術 the spell, alt 班恩 the god)."""
    alt = entry.get("alt") or []
    return [entry["zh"]] + [a for a in alt if isinstance(a, str) and a and a != entry["zh"]]


def term_label(entry: dict) -> str:
    """How a term is shown to agents: 災禍術, or 災禍術／班恩 when it has other senses."""
    return "／".join(term_choices(entry))


def term_problems(en: str, zh: str, terms: dict[str, dict], exempt: set[str]) -> list[str]:
    problems = []
    for term in find_terms(en, terms.keys()):
        if term in exempt:
            continue
        choices = term_choices(terms[term])
        if not any(c in zh for c in choices):
            want = "」或「".join(choices)
            problems.append(f"術語「{term}」必須譯為「{want}」（若此處不是該術語，請在 noterm 列出）")
    return problems
