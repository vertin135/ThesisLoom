"""Figure and table caption fields."""

from __future__ import annotations

import re
from typing import Iterable

from lxml import etree

from .model import CaptionInfo, Issue, ParagraphPlan
from .ooxml import (
    make_field_runs,
    make_run,
    paragraph_text,
    replace_paragraph_content,
    w,
)


def _label_prefix(label: str) -> str:
    if label in {"Figure", "Table"}:
        return label + " "
    return label


def caption_new_number(
    caption: CaptionInfo,
    *,
    chapter_number: str,
    sequence: int,
    numbering: str,
    separator: str,
) -> str:
    if numbering == "continuous":
        return str(sequence)
    return f"{chapter_number}{separator}{sequence}"


def apply_caption(
    p: etree._Element,
    caption: CaptionInfo,
    *,
    chapter_number: str,
    sequence: int,
    numbering: str,
    separator: str,
) -> tuple[str, str]:
    """Rewrite a caption paragraph with a SEQ field.

    Returns ``(expected_text, new_number)``.  Unrecognised or continuation
    captions are left untouched.
    """
    if caption.unrecognized or caption.is_continuation or not caption.label:
        return paragraph_text(p), caption.new_number
    label = caption.label
    prefix = _label_prefix(label)
    title = caption.title.strip()
    seq_instr = f"SEQ {caption.field_name} \\* ARABIC"
    if numbering != "continuous":
        seq_instr += " \\s 1"
    new_number = caption_new_number(
        caption,
        chapter_number=chapter_number,
        sequence=sequence,
        numbering=numbering,
        separator=separator,
    )
    children: list[etree._Element] = [make_run(prefix)]
    if numbering != "continuous":
        children.append(make_run(f"{chapter_number}{separator}"))
    children.extend(make_field_runs(seq_instr, str(sequence), dirty=True))
    if title:
        children.append(make_run(" " + title))
    replace_paragraph_content(p, children)
    caption.new_number = new_number
    expected = prefix
    if numbering != "continuous":
        expected += f"{chapter_number}{separator}"
    expected += str(sequence)
    if title:
        expected += " " + title
    return expected, new_number


_BODY_CAPTION_REF_RE = re.compile(
    r"(?P<label>图|表|Figure|Table|Fig\.?)\s*(?P<num>\d+(?:\s*[.\-－—–]\s*\d+)?)",
    re.I,
)


def scan_caption_references(plans: Iterable[ParagraphPlan]) -> list[Issue]:
    mapping: dict[tuple[str, str], str] = {}
    for plan in plans:
        if plan.role != "caption" or plan.caption is None:
            continue
        caption = plan.caption
        if not caption.old_number or not caption.new_number:
            continue
        if caption.old_number == caption.new_number:
            continue
        label = "Figure" if caption.label == "Figure" else "Table" if caption.label == "Table" else caption.label
        mapping[(label, caption.old_number)] = caption.new_number
    if not mapping:
        return []
    issues: list[Issue] = []
    for plan in plans:
        if plan.role in {"caption", "reference", "old_toc", "empty", "cover"}:
            continue
        found: list[str] = []
        for match in _BODY_CAPTION_REF_RE.finditer(plan.text):
            raw_label = match.group("label")
            label = "Figure" if raw_label.lower().rstrip(".") in {"figure", "fig"} else raw_label
            number = re.sub(r"\s+", "", match.group("num")).replace("－", "-").replace("—", "-").replace("–", "-")
            new = mapping.get((label, number))
            if new and new != number:
                text = f"{raw_label}{number} → {label}{new}"
                if text not in found:
                    found.append(text)
        if found:
            issues.append(
                Issue(
                    code="caption_reference_outdated",
                    message="正文中的题注引用可能仍是旧编号（本工具不自动改正文引用）：" + "；".join(found),
                    paragraph_id=plan.id,
                    text=plan.text.strip()[:80],
                )
            )
    return issues
