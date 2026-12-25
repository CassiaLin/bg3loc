"""Compact markup encoding for AI-facing text.

LSTag elements carry long attributes (``<LSTag Type="Status" Tooltip="PRONE">``)
that the model must not touch.  They are replaced by numbered placeholders
(``<t1>…</t1>``, ``<t2/>``) and restored byte-for-byte on return.  Other short
markup (``<i>``, ``<b>``, ``<br>``, ``<hl>``) and parameters (``[1]``,
``{name}``, ``%s``) are passed through unchanged and checked on return.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from xml.sax.saxutils import escape

from bg3loc.protected_syntax import extract_protected_tokens, validate_protected_syntax

_LSTAG_ANY = re.compile(r"<\s*(/?)\s*LSTag\b([^>]*)>", re.IGNORECASE)
_PLACEHOLDER = re.compile(r"<(/?)t([1-9][0-9]*)(/?)>")
_OTHER_TAG = re.compile(r"<\s*/?\s*(?!LSTag\b)(?!t[0-9]+\s*/?>)([A-Za-z][A-Za-z0-9]*)\b[^>]*>", re.IGNORECASE)
_PARAM = re.compile(r"\[[0-9]+\]")


@dataclass
class Encoded:
    """Source text as shown to the model plus what is needed to restore it."""

    text: str
    openings: dict[int, str] = field(default_factory=dict)
    closings: dict[int, str] = field(default_factory=dict)
    self_closing: set[int] = field(default_factory=set)
    raw: bool = False  # LSTag structure could not be paired; shown unencoded

    def to_dict(self) -> dict:
        d: dict = {}
        if self.openings:
            d["o"] = {str(k): v for k, v in self.openings.items()}
        if self.closings:
            d["c"] = {str(k): v for k, v in self.closings.items()}
        if self.self_closing:
            d["s"] = sorted(self.self_closing)
        if self.raw:
            d["raw"] = True
        return d

    @classmethod
    def from_dict(cls, text: str, d: dict) -> "Encoded":
        return cls(
            text=text,
            openings={int(k): v for k, v in d.get("o", {}).items()},
            closings={int(k): v for k, v in d.get("c", {}).items()},
            self_closing=set(d.get("s", [])),
            raw=bool(d.get("raw")),
        )


def encode(source: str) -> Encoded:
    """Replace each LSTag with a numbered placeholder."""
    if "<t" in source and _PLACEHOLDER.search(source):
        # Source already looks like our placeholder syntax; never risk ambiguity.
        return Encoded(text=source, raw=True)
    out: list[str] = []
    pos = 0
    stack: list[int] = []
    n = 0
    enc = Encoded(text="")
    for m in _LSTAG_ANY.finditer(source):
        out.append(source[pos:m.start()])
        closing, attrs = m.group(1), m.group(2)
        if closing:
            if not stack:
                return Encoded(text=source, raw=True)
            k = stack.pop()
            enc.closings[k] = m.group(0)
            out.append(f"</t{k}>")
        elif attrs.rstrip().endswith("/"):
            n += 1
            enc.openings[n] = m.group(0)
            enc.self_closing.add(n)
            out.append(f"<t{n}/>")
        else:
            n += 1
            enc.openings[n] = m.group(0)
            stack.append(n)
            out.append(f"<t{n}>")
        pos = m.end()
    if stack:
        return Encoded(text=source, raw=True)
    out.append(source[pos:])
    enc.text = "".join(out)
    return enc


class MarkupError(ValueError):
    pass


def decode(candidate: str, enc: Encoded) -> str:
    """Restore placeholders; raise MarkupError if they were altered."""
    if enc.raw or not enc.openings:
        if _PLACEHOLDER.search(candidate) and not enc.raw:
            raise MarkupError("譯文多了原文沒有的 <tN> 標記")
        return candidate
    seen: Counter = Counter()
    stack: list[int] = []
    out: list[str] = []
    pos = 0
    for m in _PLACEHOLDER.finditer(candidate):
        out.append(candidate[pos:m.start()])
        closing, num, selfc = m.group(1), int(m.group(2)), m.group(3)
        if num not in enc.openings:
            raise MarkupError(f"未知的標記 <t{num}>")
        if num in enc.self_closing:
            if closing or not selfc:
                raise MarkupError(f"<t{num}/> 必須保持單一標記的寫法")
            seen[(num, "s")] += 1
            out.append(enc.openings[num])
        elif closing:
            if not stack or stack[-1] != num:
                raise MarkupError(f"</t{num}> 的位置或巢狀順序不正確")
            stack.pop()
            seen[(num, "c")] += 1
            out.append(enc.closings[num])
        else:
            if selfc:
                raise MarkupError(f"<t{num}> 需要成對的 </t{num}>")
            stack.append(num)
            seen[(num, "o")] += 1
            out.append(enc.openings[num])
        pos = m.end()
    out.append(candidate[pos:])
    if stack:
        raise MarkupError(f"<t{stack[-1]}> 缺少結尾 </t{stack[-1]}>")
    expected: Counter = Counter()
    for k in enc.openings:
        if k in enc.self_closing:
            expected[(k, "s")] += 1
        else:
            expected[(k, "o")] += 1
            expected[(k, "c")] += 1
    if seen != expected:
        missing = sorted({k for (k, _), v in (expected - seen).items()})
        extra = sorted({k for (k, _), v in (seen - expected).items()})
        parts = []
        if missing:
            parts.append("缺少 " + "、".join(f"<t{k}>" for k in missing))
        if extra:
            parts.append("重複 " + "、".join(f"<t{k}>" for k in extra))
        raise MarkupError("；".join(parts))
    return "".join(out)


def _other_tags(text: str) -> Counter:
    return Counter(m.group(0) for m in _OTHER_TAG.finditer(text))


def check(source: str, decoded: str) -> list[str]:
    """Compare markup and parameters of the restored candidate with the source."""
    problems: list[str] = []
    src_tags, dst_tags = _other_tags(source), _other_tags(decoded)
    if src_tags != dst_tags:
        missing = list((src_tags - dst_tags).elements())
        extra = list((dst_tags - src_tags).elements())
        if missing:
            problems.append("缺少標記 " + " ".join(missing))
        if extra:
            problems.append("多出標記 " + " ".join(extra))
    if Counter(_PARAM.findall(source)) != Counter(_PARAM.findall(decoded)):
        problems.append("參數 [N] 遺失、重複或編號改變")
    for issue in validate_protected_syntax(extract_protected_tokens(source), decoded):
        if issue.kind == "missing":
            problems.append("缺少參數 " + " ".join(issue.details))
        elif issue.kind == "added":
            problems.append("多出參數 " + " ".join(issue.details))
        elif issue.kind == "markup":
            problems.append("LSTag 結構錯誤")
    if any(ord(c) < 32 and c not in "\n\t" for c in decoded) or "\r" in decoded:
        problems.append("含有語言檔不能儲存的控制字元")
    else:
        try:
            ET.fromstring("<r>" + escape(decoded) + "</r>")
        except ET.ParseError:
            problems.append("含有語言檔不能儲存的字元")
    return problems


def check_raw(source: str, candidate: str) -> list[str]:
    """`check` for text that was never placeholder-encoded (human mode): the
    LSTag elements themselves must also be the same as in the source."""
    src = Counter(m.group(0) for m in _LSTAG_ANY.finditer(source))
    dst = Counter(m.group(0) for m in _LSTAG_ANY.finditer(candidate))
    problems: list[str] = []
    if src != dst:
        missing = list((src - dst).elements())
        extra = list((dst - src).elements())
        if missing:
            problems.append("缺少標記 " + " ".join(missing))
        if extra:
            problems.append("多出或被改動的標記 " + " ".join(extra))
    return problems + check(source, candidate)


def has_markup(text: str) -> bool:
    return bool(_LSTAG_ANY.search(text) or _OTHER_TAG.search(text) or _PARAM.search(text)
                or extract_protected_tokens(text))
