"""Resolve Word automatic numbering into visible text.

The formatter needs this when the draft numbers headings automatically but the
school template does not.  In that case the number has to become literal text
before the template style is applied.  The resolver also powers cached TOC
text for templates whose heading styles keep automatic numbering.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from lxml import etree

from .ooxml import W_NS, paragraph_text, val, w


@dataclass
class NumberingResult:
    text: str
    num_id: int
    ilvl: int
    fmt: str


def _int(value: str | None, default: int = 0) -> int:
    try:
        return int(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        return default


def _roman(number: int) -> str:
    if number <= 0:
        return str(number)
    pairs = [
        (1000, "M"),
        (900, "CM"),
        (500, "D"),
        (400, "CD"),
        (100, "C"),
        (90, "XC"),
        (50, "L"),
        (40, "XL"),
        (10, "X"),
        (9, "IX"),
        (5, "V"),
        (4, "IV"),
        (1, "I"),
    ]
    out = []
    for value, symbol in pairs:
        while number >= value:
            out.append(symbol)
            number -= value
    return "".join(out)


def _letters(number: int, upper: bool) -> str:
    if number <= 0:
        return str(number)
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if upper else "abcdefghijklmnopqrstuvwxyz"
    out = ""
    while number:
        number, rem = divmod(number - 1, 26)
        out = alphabet[rem] + out
    return out


_CN_DIGITS = "零一二三四五六七八九"
_CN_LEGAL = "零壹贰叁肆伍陆柒捌玖"


def _chinese(number: int, *, legal: bool = False) -> str:
    digits = _CN_LEGAL if legal else _CN_DIGITS
    units = "拾佰仟" if legal else "十百千"
    if number == 0:
        return digits[0]
    if number < 0:
        return str(number)

    def under_10000(n: int) -> str:
        parts: list[str] = []
        zero_pending = False
        for unit_value, unit in ((1000, units[2]), (100, units[1]), (10, units[0]), (1, "")):
            digit = (n // unit_value) % 10
            if digit:
                if zero_pending and parts:
                    parts.append(digits[0])
                parts.append(digits[digit] + unit)
                zero_pending = False
            elif parts:
                zero_pending = True
        text = "".join(parts)
        # 10-19 are conventionally written 十, 十一 rather than 一十, 一十一.
        if not legal and 10 <= n < 20:
            text = text[1:]
        return text

    if number < 10000:
        return under_10000(number)
    high, low = divmod(number, 10000)
    text = under_10000(high) + ("万" if legal else "万")
    if low:
        text += digits[0] + under_10000(low)
    return text


def format_number(number: int, fmt: str) -> str:
    fmt = (fmt or "decimal").strip()
    if fmt == "decimal":
        return str(number)
    if fmt == "decimalZero":
        return f"{number:02d}"
    if fmt == "upperLetter":
        return _letters(number, True)
    if fmt == "lowerLetter":
        return _letters(number, False)
    if fmt == "upperRoman":
        return _roman(number)
    if fmt == "lowerRoman":
        return _roman(number).lower()
    if fmt in {"chineseCountingThousand", "chineseCounting", "ideographDigital", "japaneseCounting"}:
        return _chinese(number)
    if fmt in {"chineseLegalSimplified", "ideographLegalTraditional"}:
        return _chinese(number, legal=True)
    if fmt == "none":
        return ""
    return str(number)


class NumberingResolver:
    """Stateful resolver for one numbering part.

    Word numbering counters are per ``w:num`` instance, not per abstract
    definition.  Drafts frequently create a fresh numId for each chapter,
    which is exactly what this class models.
    """

    def __init__(
        self,
        numbering_root: etree._Element | None,
        style_numpr: Callable[[str], tuple[int, int] | None] | None = None,
    ) -> None:
        self.root = numbering_root
        self.style_numpr = style_numpr
        self.abstract: dict[int, dict[int, dict]] = {}
        self.nums: dict[int, dict] = {}
        self.state: dict[int, dict[int, dict]] = {}
        if numbering_root is not None:
            self._read(numbering_root)

    def _read(self, root: etree._Element) -> None:
        for abs_node in root.findall(w("abstractNum")):
            abs_id = _int(abs_node.get(w("abstractNumId")), -1)
            levels: dict[int, dict] = {}
            for lvl in abs_node.findall(w("lvl")):
                ilvl = _int(lvl.get(w("ilvl")), 0)
                levels[ilvl] = self._read_lvl(lvl)
            self.abstract[abs_id] = levels
        for num_node in root.findall(w("num")):
            num_id = _int(num_node.get(w("numId")), -1)
            abs_ref = num_node.find(w("abstractNumId"))
            if abs_ref is None:
                continue
            overrides: dict[int, dict] = {}
            for override in num_node.findall(w("lvlOverride")):
                ilvl = _int(override.get(w("ilvl")), 0)
                start_override = override.find(w("startOverride"))
                data: dict = {}
                if start_override is not None:
                    data["start"] = _int(val(start_override), 1)
                lvl_override = override.find(w("lvl"))
                if lvl_override is not None:
                    data.update(self._read_lvl(lvl_override))
                overrides[ilvl] = data
            self.nums[num_id] = {
                "abstract": _int(val(abs_ref), -1),
                "overrides": overrides,
            }

    @staticmethod
    def _read_lvl(lvl: etree._Element) -> dict:
        fmt = lvl.find(w("numFmt"))
        text = lvl.find(w("lvlText"))
        start = lvl.find(w("start"))
        restart = lvl.find(w("lvlRestart"))
        return {
            "fmt": val(fmt) or "decimal",
            "text": val(text),
            "start": _int(val(start), 1),
            "restart": _int(val(restart), 0) if restart is not None else None,
        }

    def _level_def(self, num_id: int, ilvl: int) -> dict | None:
        num = self.nums.get(num_id)
        if num is None:
            return None
        override = num["overrides"].get(ilvl, {})
        base = self.abstract.get(num["abstract"], {}).get(ilvl)
        if base is None and not override:
            return None
        merged = dict(base or {"fmt": "decimal", "text": "%1", "start": 1, "restart": None})
        if "start" in override:
            merged["start"] = override["start"]
        for key in ("fmt", "text", "restart"):
            if key in override:
                merged[key] = override[key]
        return merged

    def level_definition(self, num_id: int, ilvl: int) -> dict | None:
        """Public read-only access to a merged level definition."""
        return self._level_def(num_id, ilvl)

    def _ensure_state(self, num_id: int) -> dict[int, dict]:
        if num_id not in self.state:
            state: dict[int, dict] = {}
            num = self.nums.get(num_id)
            if num:
                for ilvl in range(9):
                    level = self._level_def(num_id, ilvl)
                    if level is not None:
                        state[ilvl] = {
                            "value": level["start"],
                            "used": False,
                            "start": level["start"],
                        }
            self.state[num_id] = state
        return self.state[num_id]

    def resolve(self, num_id: int, ilvl: int) -> NumberingResult | None:
        if num_id == 0:
            return None
        level = self._level_def(num_id, ilvl)
        if level is None:
            return None
        state = self._ensure_state(num_id)
        if ilvl not in state:
            state[ilvl] = {"value": level["start"], "used": False, "start": level["start"]}
        # Deeper counters restart whenever a higher level is used.
        for deeper in range(ilvl + 1, 9):
            deeper_level = self._level_def(num_id, deeper)
            if deeper_level is not None:
                state[deeper] = {
                    "value": deeper_level["start"],
                    "used": False,
                    "start": deeper_level["start"],
                }
        current = state[ilvl]
        if current["used"]:
            current["value"] += 1
        else:
            current["value"] = current["start"]
            current["used"] = True

        fmt = level["fmt"]
        if fmt == "none" or not level["text"]:
            return None
        text = level["text"]
        for n in range(9, 0, -1):
            token = f"%{n}"
            if token not in text:
                continue
            lvl_def = self._level_def(num_id, n - 1)
            if lvl_def is None:
                replacement = str(state.get(n - 1, {}).get("value", 1))
            else:
                replacement = format_number(
                    state.get(n - 1, {}).get("value", lvl_def["start"]),
                    lvl_def["fmt"],
                )
            text = text.replace(token, replacement)
        return NumberingResult(text=text, num_id=num_id, ilvl=ilvl, fmt=fmt)

    def resolve_paragraph(self, p: etree._Element) -> NumberingResult | None:
        numpr = p.find(w("pPr") + "/" + w("numPr"))
        num_id: int | None = None
        ilvl: int | None = None
        if numpr is not None:
            num_id = _int(val(numpr.find(w("numId"))), -1)
            ilvl = _int(val(numpr.find(w("ilvl"))), 0)
        else:
            style_id = val(p.find(w("pPr") + "/" + w("pStyle")))
            if style_id and self.style_numpr:
                found = self.style_numpr(style_id)
                if found:
                    num_id, ilvl = found
        if num_id is None or num_id <= 0:
            return None
        return self.resolve(num_id, ilvl or 0)

    def snapshot(self) -> dict[int, dict[int, dict]]:
        return {
            num_id: {lvl: dict(data) for lvl, data in levels.items()}
            for num_id, levels in self.state.items()
        }
