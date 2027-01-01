"""Rule-based recognition of thesis structure.

Only structure that can be recognised with confidence is changed.  Short,
title-like paragraphs without a heading style or number are left as body text
and listed in the report so the user can override them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

from lxml import etree

from .model import CaptionInfo, Classification, Issue, ParagraphPlan
from .numbering import NumberingResolver
from .ooxml import (
    W_NS,
    local_name,
    paragraph_has_drawing,
    paragraph_is_blank,
    paragraph_text,
    p_style,
    val,
    w,
)
from .styles import index_styles, style_numpr_resolver


_WS_RE = re.compile(r"[\s\u3000]+")
_TOC_TITLES = {"目录", "目次", "contents", "tableofcontents"}
_FRONT_TITLES = {"摘要", "中文摘要", "abstract", "英文摘要", "摘要abstract"}
_REFERENCE_TITLES = {"参考文献", "references", "bibliography", "参考书目"}
_BACK_TITLES = {
    "致谢",
    "致谢辞",
    "acknowledgements",
    "acknowledgments",
    "acknowledgement",
    "acknowledgment",
}

_CHAPTER_RE = re.compile(
    r"^\s*(?P<prefix>第\s*[0-9一二三四五六七八九十百零〇两]+\s*(?P<unit>章|节|篇|部分))\s*"
)
_EN_CHAPTER_RE = re.compile(r"^\s*(?P<prefix>(?:chapter|section)\s+\d+)\s+", re.I)
_CN_ENUM_RE = re.compile(r"^\s*(?P<prefix>[一二三四五六七八九十]+[、.．])\s*")
_CN_PAREN_RE = re.compile(r"^\s*(?P<prefix>[（(][一二三四五六七八九十]+[）)])\s*")
_DOTTED_RE = re.compile(r"^\s*(?P<prefix>\d+(?:\.\d+){1,3})[、.．]?\s*(?=\S)")
_ENUM_RE = re.compile(r"^\s*(?P<prefix>\d+[、.．]?)\s+(?=\S)")

_CAPTION_RE = re.compile(
    r"^\s*(?P<label>图|表|Figure|Fig\.?|Table)\s*"
    r"(?P<num>(?:[A-Za-z]\s*)?\d+(?:\s*[.\-－—–]\s*\d+)?)?"
    r"(?P<sep>\s*[：:、.．]\s*|\s+)"
    r"(?P<title>.*)$",
    re.I,
)
_CAPTION_VERBS = ("展示", "所示", "给出", "表明", "显示", "说明", "为", "是")
_SENTENCE_END = "。；;.!！?？"
_DOTTED_LEADER_RE = re.compile(r"(?:\.{3,}|…{2,}|·{3,}|-{4,})\s*\d+\s*$")
_REFERENCE_HINT_RE = re.compile(r"\[[A-Z]{1,2}(?:/[A-Z]{1,2})?\]|https?://|doi|10\.\d{4,}/", re.I)
_YEAR_RE = re.compile(r"(?:19|20)\d{2}")


@dataclass
class StyleInfo:
    id: str
    name: str
    outline_level: int | None


class DraftStyleResolver:
    def __init__(self, styles_root: etree._Element | None) -> None:
        self.records = index_styles(styles_root) if styles_root is not None else {}

    def name(self, style_id: str) -> str:
        return self.records.get(style_id, {}).get("name", "")

    def outline_level(self, style_id: str) -> int | None:
        seen: set[str] = set()
        current = style_id
        while current and current not in seen:
            seen.add(current)
            record = self.records.get(current)
            if record is None:
                return None
            ppr = record["element"].find(w("pPr"))
            if ppr is not None:
                outline = ppr.find(w("outlineLvl"))
                if outline is not None:
                    try:
                        level = int(val(outline))
                    except ValueError:
                        level = 9
                    if 0 <= level <= 3:
                        return level + 1
                    return None
            current = record["basedOn"]
        return None

    def heading_level(self, style_id: str) -> int | None:
        name = _norm_style_name(self.name(style_id))
        match = re.fullmatch(r"(?:heading|标题)\s*([1-4])", name)
        if match:
            return int(match.group(1))
        if name in {"一级标题", "章标题"}:
            return 1
        if name in {"二级标题", "节标题"}:
            return 2
        if name == "三级标题":
            return 3
        if name == "四级标题":
            return 4
        return self.outline_level(style_id)

    def is_caption_style(self, style_id: str) -> bool:
        name = _norm_style_name(self.name(style_id))
        return name in {"caption", "题注", "图题", "表题", "图注", "表注"} or "caption" in name

    def is_toc_entry_style(self, style_id: str) -> bool:
        name = _norm_style_name(self.name(style_id))
        if re.fullmatch(r"(?:toc|目录)\s*[123]", name):
            return True
        return style_id.upper() in {"TOC1", "TOC2", "TOC3"}


def _norm_style_name(name: str) -> str:
    return _WS_RE.sub(" ", (name or "").strip().lower().replace("\u3000", " "))


def _norm_title(text: str) -> str:
    return _WS_RE.sub("", text or "").strip("：:").lower()


def _manual_number_info(text: str) -> tuple[str, int, str, int] | None:
    """Return (prefix, prefix_length, number_text, heading_level)."""
    for pattern, level in (
        (_CHAPTER_RE, 1),
        (_EN_CHAPTER_RE, 1),
        (_CN_PAREN_RE, 2),
        (_CN_ENUM_RE, 1),
    ):
        match = pattern.match(text)
        if match:
            prefix = match.group("prefix")
            prefix_len = match.end()
            number = prefix.strip()
            if pattern is _CHAPTER_RE and match.groupdict().get("unit") == "节":
                level = 2
            return prefix, prefix_len, number, level
    match = _DOTTED_RE.match(text)
    if match:
        prefix = match.group("prefix")
        level = min(4, prefix.count(".") + 1)
        return prefix, match.end(), prefix, level
    match = _ENUM_RE.match(text)
    if match:
        prefix = match.group("prefix")
        bare = prefix.rstrip(".．、")
        if bare.isdigit() and len(bare) == 4 and text[match.end():].startswith("年"):
            return None
        return prefix, match.end(), prefix, 1
    return None


def _direct_outline_level(p: etree._Element) -> int | None:
    outline = p.find(w("pPr") + "/" + w("outlineLvl"))
    if outline is None:
        return None
    try:
        level = int(val(outline))
    except ValueError:
        return None
    return level + 1 if 0 <= level <= 3 else None


def _special_role(text: str) -> str | None:
    norm = _norm_title(text)
    if not norm or len(norm) > 30:
        return None
    if norm in _TOC_TITLES:
        return "toc_title"
    if norm in _FRONT_TITLES:
        return "front_heading"
    if norm in _REFERENCE_TITLES:
        return "references_heading"
    if norm in _BACK_TITLES or norm.startswith("攻读"):
        return "back_heading"
    if norm.startswith("附录") or norm.startswith("appendix"):
        return "appendix_heading"
    return None


def _normalise_caption_label(raw: str) -> tuple[str, str]:
    lower = raw.lower().rstrip(".")
    if lower in {"fig", "figure"}:
        return "Figure", "Figure"
    if lower == "table":
        return "Table", "Table"
    if raw == "图":
        return "图", "图"
    return "表", "表"


def parse_caption(text: str, *, style_caption: bool = False) -> CaptionInfo | None:
    stripped = (text or "").strip()
    if not stripped:
        return None
    if stripped.startswith("续表"):
        title = stripped[2:].lstrip(" \t：:、.．-—–")
        return CaptionInfo(label="表", title=title, is_continuation=True, raw_label="续表", field_name="表")
    match = _CAPTION_RE.match(stripped)
    if not match:
        if style_caption:
            return CaptionInfo(label="", title=stripped, unrecognized=True)
        return None
    label, field_name = _normalise_caption_label(match.group("label"))
    number = match.group("num")
    if number:
        number = re.sub(r"\s+", "", number).replace("－", "-").replace("—", "-").replace("–", "-")
    title = (match.group("title") or "").strip()
    if not title and not number:
        return None
    return CaptionInfo(
        label=label,
        title=title,
        old_number=number,
        field_name=field_name,
        raw_label=match.group("label"),
    )


def _caption_context(body: etree._Element, index: int) -> bool:
    children = list(body)
    for step in (-1, 1):
        pos = index + step
        for _ in range(3):
            if pos < 0 or pos >= len(children):
                break
            node = children[pos]
            tag = local_name(node)
            if tag == "tbl":
                return True
            if tag == "p":
                if paragraph_has_drawing(node):
                    return True
                if paragraph_text(node).strip():
                    break
            pos += step
    return False


def _looks_like_reference(text: str) -> bool:
    stripped = text.strip()
    if len(stripped) < 12:
        return False
    if _REFERENCE_HINT_RE.search(stripped):
        return True
    if _YEAR_RE.search(stripped) and ("." in stripped or "．" in stripped or "，" in stripped):
        return True
    return False


def _is_short_title_like(text: str) -> bool:
    stripped = text.strip()
    if not stripped or len(stripped) > 32:
        return False
    if stripped[-1] in _SENTENCE_END:
        return False
    if _CAPTION_RE.match(stripped) and parse_caption(stripped):
        return False
    return True


def classify_document(
    document,
    styles_root: etree._Element | None,
    numbering_root: etree._Element | None,
    *,
    overrides: dict[str, str] | None = None,
    toc_levels: int = 3,
) -> Classification:
    body = document.element.body
    children = list(body)
    style_resolver = DraftStyleResolver(styles_root)
    numbering = NumberingResolver(numbering_root, style_numpr_resolver(styles_root)) if numbering_root is not None else None

    result = Classification(body_child_count=len(children))
    started = False
    toc_mode = False
    reference_mode = False
    paragraph_seq = 0

    for index, child in enumerate(children):
        tag = local_name(child)
        if tag == "tbl":
            result.table_count += 1
            continue
        if tag != "p":
            if tag == "sdt":
                gallery = child.find(".//" + w("docPartGallery"))
                instr = "".join(node.text or "" for node in child.iter(w("instrText")))
                if (gallery is not None and val(gallery) == "Table of Contents") or "TOC" in instr:
                    result.toc_sdt_indices.append(index)
                else:
                    result.warnings.append(
                        Issue(
                            code="content_control",
                            message="文档包含目录以外的内容控件，其中的段落不会被自动套用样式，请人工检查。",
                        )
                    )
            continue

        paragraph_seq += 1
        text = paragraph_text(child)
        stripped = text.strip()
        style_id = p_style(child)
        style_name = style_resolver.name(style_id)
        plan = ParagraphPlan(
            id=f"P{paragraph_seq:04d}",
            orig_index=index,
            text=text,
            style_id=style_id,
            style_name=style_name,
        )
        result.paragraph_count += 1

        style_level = style_resolver.heading_level(style_id)
        outline_level = _direct_outline_level(child)
        if outline_level is not None:
            style_level = outline_level
        style_caption = style_resolver.is_caption_style(style_id)

        special = _special_role(stripped) if stripped else None
        manual_info = _manual_number_info(stripped) if stripped else None
        pattern_level = manual_info[3] if manual_info else None

        # Trust a concrete numbering pattern over a generic heading style.
        heading_level: int | None = None
        if pattern_level is not None and (style_level is not None or _is_short_title_like(stripped)):
            heading_level = pattern_level
        elif style_level is not None:
            heading_level = style_level
        if heading_level is not None:
            # A numbered body-like sentence is not a heading.
            if style_level is None and (
                len(stripped) > 80 or stripped[-1:] in _SENTENCE_END
            ):
                heading_level = None

        if special:
            plan.role = special
            plan.heading_level = 1
            plan.toc_level = 0 if special == "toc_title" else 1
            plan.section = "front" if special in {"front_heading", "toc_title"} else "body"
            plan.remove = False
            started = True
            toc_mode = special == "toc_title"
            reference_mode = special == "references_heading"
            if special == "toc_title" and result.toc_title_index is None:
                result.toc_title_index = index
            if special == "references_heading" and result.first_body_h1_index is None:
                result.first_body_h1_index = index
            result.plans.append(plan)
            continue

        if toc_mode:
            if heading_level is not None:
                toc_mode = False
            else:
                if not stripped:
                    plan.role = "empty"
                    plan.remove = True
                    result.plans.append(plan)
                    continue
                if style_resolver.is_toc_entry_style(style_id) or _DOTTED_LEADER_RE.search(stripped):
                    plan.role = "old_toc"
                    plan.old_toc = True
                    plan.remove = True
                    plan.section = "front"
                    result.plans.append(plan)
                    continue
                # A non-heading, non-TOC line ends the contents block.
                toc_mode = False

        if not started:
            if heading_level == 1:
                started = True
            else:
                plan.role = "cover"
                plan.section = "cover"
                plan.remove = False
                result.plans.append(plan)
                continue

        if reference_mode:
            if heading_level is not None and stripped:
                reference_mode = False
                # Fall through to heading handling.
            else:
                if not stripped:
                    plan.role = "empty"
                    plan.remove = True
                    result.plans.append(plan)
                    continue
                if _looks_like_reference(stripped):
                    plan.role = "reference"
                    plan.section = "body"
                    result.plans.append(plan)
                    continue
                plan.role = "body"
                plan.section = "body"
                result.warnings.append(
                    Issue(
                        code="reference_short_skipped",
                        message="参考文献部分有一段文字不像完整条目，按正文保留，请人工确认。",
                        paragraph_id=plan.id,
                        text=stripped[:80],
                    )
                )
                result.plans.append(plan)
                continue

        if heading_level is not None:
            plan.role = f"h{heading_level}"
            plan.heading_level = heading_level
            plan.toc_level = heading_level
            plan.section = "body"
            plan.remove = False
            started = True
            if result.first_body_h1_index is None and heading_level == 1:
                result.first_body_h1_index = index
            if manual_info:
                prefix, prefix_len, number, _ = manual_info
                plan.manual_prefix = prefix
                plan.manual_prefix_len = prefix_len
                plan.number_text = number
                plan.numbered = True
            if numbering is not None:
                numbered = numbering.resolve_paragraph(child)
                if numbered is not None and numbered.text:
                    plan.auto_numbered = True
                    plan.numbered = True
                    plan.number_text = numbered.text
            result.plans.append(plan)
            continue

        caption = parse_caption(stripped, style_caption=style_caption)
        if caption is not None:
            context = _caption_context(body, index)
            accepted = style_caption or context
            if not accepted and caption.old_number and caption.title:
                adjacent = bool(re.match(r"^\s*(?:图|表|Figure|Fig\.?|Table)\s*(?:[A-Za-z]\s*)?\d", stripped, re.I))
                accepted = adjacent and not caption.title.startswith(_CAPTION_VERBS)
            if accepted:
                plan.role = "caption"
                plan.caption = caption
                plan.section = "body"
                if caption.unrecognized:
                    result.warnings.append(
                        Issue(
                            code="caption_unrecognized",
                            message="该段使用题注样式，但没有识别出“图/表”编号，已保留原文。",
                            paragraph_id=plan.id,
                            text=stripped[:80],
                        )
                    )
                elif caption.is_continuation:
                    result.warnings.append(
                        Issue(
                            code="caption_continuation",
                            message="识别为续表题注，未重新编号，请人工确认。",
                            paragraph_id=plan.id,
                            text=stripped[:80],
                        )
                    )
                result.plans.append(plan)
                continue

        if paragraph_is_blank(child):
            plan.role = "empty"
            plan.remove = True
            plan.section = "body"
            result.plans.append(plan)
            continue

        plan.role = "body"
        plan.section = "body"
        if _is_short_title_like(stripped) and len(stripped) <= 32:
            all_bold = True
            runs = list(child.iter(w("r")))
            has_text = False
            for run in runs:
                run_text = "".join(t.text or "" for t in run.iter(w("t")))
                if not run_text.strip():
                    continue
                has_text = True
                rpr = run.find(w("rPr"))
                bold = rpr is not None and rpr.find(w("b")) is not None
                if not bold:
                    all_bold = False
                    break
            if has_text and all_bold:
                result.warnings.append(
                    Issue(
                        code="looks_like_heading",
                        message="这一段像标题但没有标题样式或编号，已按正文保留。可用 --roles 指定级别。",
                        paragraph_id=plan.id,
                        text=stripped[:80],
                    )
                )
        result.plans.append(plan)

    # A document with no recognised chapter heading still gets body formatting.
    if not started:
        for plan in result.plans:
            if plan.role == "cover":
                plan.role = "body"
                plan.section = "body"
        result.warnings.append(
            Issue(
                code="no_structure",
                message="没有识别到章节标题，整篇按正文处理；请检查标题样式或使用 --roles 指定。",
            )
        )

    # Apply user overrides after rule-based classification.
    if overrides:
        for plan in result.plans:
            role = overrides.get(plan.id)
            if not role:
                continue
            plan.role = role
            plan.remove = False
            if role in {"h1", "h2", "h3", "h4"}:
                plan.heading_level = int(role[1])
                plan.toc_level = plan.heading_level
                plan.section = "body"
                plan.caption = None
            elif role == "caption":
                plan.heading_level = 0
                plan.toc_level = 0
                plan.section = "body"
                plan.caption = parse_caption(plan.text, style_caption=True)
            elif role == "cover":
                plan.heading_level = 0
                plan.toc_level = 0
                plan.section = "cover"
                plan.caption = None
            elif role == "body":
                plan.heading_level = 0
                plan.toc_level = 0
                plan.section = "body"
                plan.caption = None
            elif role in {"front_heading", "references_heading", "back_heading", "appendix_heading"}:
                plan.heading_level = 1
                plan.toc_level = 1
                plan.section = "body" if role != "front_heading" else "front"
                plan.caption = None

    # TOC levels: exclude headings deeper than the requested level.
    for plan in result.plans:
        if plan.toc_level > toc_levels:
            plan.toc_level = 0
        if plan.role == "toc_title":
            plan.toc_level = 0

    # Document-level warnings.
    xml = etree.tostring(document.element, encoding="unicode")
    if "<w:ins " in xml or "<w:del " in xml:
        result.warnings.append(
            Issue(
                code="tracked_changes",
                message="论文稿含未处理的修订，输出会保留这些修订；建议先在 Word 中接受或拒绝修订。",
            )
        )
    if "<w:txbxContent" in xml:
        result.warnings.append(
            Issue(
                code="text_boxes",
                message="论文稿包含文本框，文本框内的文字不会被自动排版。",
            )
        )
    # Landscape pages: inspect every section in the draft.
    for sect in document.element.iter(w("sectPr")):
        pg_sz = sect.find(w("pgSz"))
        if pg_sz is None:
            continue
        try:
            width = int(pg_sz.get(w("w"), "0"))
            height = int(pg_sz.get(w("h"), "0"))
        except ValueError:
            continue
        if pg_sz.get(w("orient")) == "landscape" or width > height:
            result.warnings.append(
                Issue(
                    code="landscape",
                    message="检测到横向页面；本版本会按模板统一纵向分节，请排版后手工把横向页设回横向。",
                )
            )
            break

    return result
