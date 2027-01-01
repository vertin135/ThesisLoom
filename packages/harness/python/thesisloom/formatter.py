"""Main thesis formatting pipeline."""

from __future__ import annotations

import re
import tempfile
import zipfile
from copy import deepcopy
from pathlib import Path
from typing import Iterable

from docx import Document
from lxml import etree

from .captions import apply_caption, scan_caption_references
from .classify import classify_document
from .docx_io import prepare_working_copy
from .model import (
    Classification,
    FormatOptions,
    FormatReport,
    Issue,
    ParagraphPlan,
)
from .numbering import NumberingResolver
from .ooxml import (
    add,
    ensure_ppr,
    insert_text_before_runs,
    local_name,
    make_field_runs,
    make_run,
    paragraph_has_drawing,
    paragraph_is_blank,
    paragraph_text,
    p_style,
    set_p_style,
    strip_paragraph_run_formatting,
    strip_ppr_for_style,
    trim_leading_text,
    val,
    w,
    w_el,
)
from .references import ReferenceResult, format_reference_list
from .styles import (
    TemplateProfile,
    analyze_template,
    extract_header_text,
    extract_page_setup,
    index_styles,
    read_zip_xml,
    style_numpr_resolver,
)
from .toc import BookmarkAllocator, TocEntry, apply_toc_title, build_toc_sdt, make_toc_title
from .verify import collect_tables, verify_docx


_SECT_ORDER = [
    "headerReference",
    "footerReference",
    "footnotePr",
    "endnotePr",
    "type",
    "pgSz",
    "pgMar",
    "paperSrc",
    "pgBorders",
    "lnNumType",
    "pgNumType",
    "cols",
    "formProt",
    "vAlign",
    "noEndnote",
    "titlePg",
    "textDirection",
    "bidi",
    "rtlGutter",
    "docGrid",
    "printerSettings",
    "sectPrChange",
]


def _zip_xml(path: Path, name: str) -> etree._Element | None:
    with zipfile.ZipFile(path) as z:
        return read_zip_xml(z, name)


def _sect_set(sect: etree._Element, node: etree._Element) -> None:
    local = local_name(node)
    for existing in list(sect.findall(w(local))):
        sect.remove(existing)
    try:
        target = _SECT_ORDER.index(local)
    except ValueError:
        sect.append(node)
        return
    insert_at = len(sect)
    for i, child in enumerate(sect):
        try:
            current = _SECT_ORDER.index(local_name(child))
        except ValueError:
            continue
        if current > target:
            insert_at = i
            break
    sect.insert(insert_at, node)


def _set_section_type(section, type_value: str) -> None:
    _sect_set(section._sectPr, w_el("type", val=type_value))


def _set_page_numbering(section, fmt: str | None, start: int | None) -> None:
    sect = section._sectPr
    for existing in list(sect.findall(w("pgNumType"))):
        sect.remove(existing)
    if fmt is None:
        return
    attrs = {"fmt": fmt}
    if start is not None:
        attrs["start"] = str(start)
    _sect_set(sect, w_el("pgNumType", **attrs))


def _page_setup_element(profile: TemplateProfile) -> etree._Element:
    if profile.page_setup_xml:
        try:
            return etree.fromstring(profile.page_setup_xml.encode("utf-8"))
        except etree.XMLSyntaxError:
            pass
    sect = w_el("sectPr")
    sect.append(w_el("pgSz", w="11906", h="16838"))
    sect.append(
        w_el(
            "pgMar",
            top="1440",
            right="1800",
            bottom="1440",
            left="1800",
            header="851",
            footer="992",
            gutter="0",
        )
    )
    return sect


def _make_section_break(page_setup: etree._Element, type_value: str) -> etree._Element:
    p = etree.Element(w("p"))
    ppr = etree.SubElement(p, w("pPr"))
    sect = deepcopy(page_setup)
    _sect_set(sect, w_el("type", val=type_value))
    ppr.append(sect)
    return p


def _clear_hf(obj) -> None:
    obj.is_linked_to_previous = False
    element = obj._element
    for child in list(element):
        element.remove(child)
    etree.SubElement(element, w("p"))


def _set_hf(obj, runs: Iterable[etree._Element], style_id: str | None) -> None:
    obj.is_linked_to_previous = False
    element = obj._element
    for child in list(element):
        element.remove(child)
    p = etree.SubElement(element, w("p"))
    ppr = etree.SubElement(p, w("pPr"))
    if style_id:
        etree.SubElement(ppr, w("pStyle")).set(w("val"), style_id)
    etree.SubElement(ppr, w("jc")).set(w("val"), "center")
    for run in runs:
        p.append(run)


def _runs_text(text: str) -> list[etree._Element]:
    return [make_run(text)] if text else []


def _remove_page_breaks(p: etree._Element) -> None:
    for br in list(p.iter(w("br"))):
        if br.get(w("type")) != "page":
            continue
        run = br.getparent()
        if run is None:
            continue
        run.remove(br)
        if run.tag == w("r") and all(child.tag == w("rPr") for child in run):
            parent = run.getparent()
            if parent is not None:
                parent.remove(run)


def _add_numpr_zero(p: etree._Element) -> None:
    ppr = ensure_ppr(p)
    for existing in list(ppr.findall(w("numPr"))):
        ppr.remove(existing)
    numpr = w_el("numPr")
    numpr.append(w_el("ilvl", val="0"))
    numpr.append(w_el("numId", val="0"))
    ppr.append(numpr)


def _style_id(profile: TemplateProfile, role: str) -> str:
    if role in {"h1", "h2", "h3", "h4"}:
        return profile.style_ids.get(role) or profile.style_ids.get("normal", "Normal")
    if role in {"front_heading", "references_heading", "back_heading", "appendix_heading"}:
        return profile.style_ids.get("h1") or profile.style_ids.get("normal", "Normal")
    if role == "caption":
        return profile.style_ids.get("caption") or profile.style_ids.get("normal", "Normal")
    if role == "reference":
        return profile.style_ids.get("reference") or profile.style_ids.get("normal", "Normal")
    if role == "toc_title":
        return profile.style_ids.get("toc_title") or profile.style_ids.get("h1") or profile.style_ids.get("normal", "Normal")
    return profile.style_ids.get("normal", "Normal")


def _apply_heading(
    p: etree._Element,
    plan: ParagraphPlan,
    profile: TemplateProfile,
) -> None:
    style_role = plan.role if plan.role in {"h1", "h2", "h3", "h4"} else "h1"
    style_id = _style_id(profile, style_role)
    visible = profile.heading_numbering_visible.get(style_role, False) if plan.role in {"h1", "h2", "h3", "h4"} else False
    if plan.role in {"h1", "h2", "h3", "h4"}:
        if visible:
            if plan.manual_prefix and plan.text.lstrip().startswith(plan.manual_prefix.strip()):
                # Trim the manual number wherever it starts after leading whitespace.
                leading = len(plan.text) - len(plan.text.lstrip())
                trim_leading_text(p, leading + plan.manual_prefix_len)
        else:
            if plan.auto_numbered:
                number = plan.number_text
                if number and not plan.text.lstrip().startswith(number):
                    separator = "" if number.endswith(("、", ".", "．")) else " "
                    insert_text_before_runs(p, number + separator)
        strip_ppr_for_style(p, keep_numpr=False)
        set_p_style(p, style_id)
        if visible and not plan.numbered:
            _add_numpr_zero(p)
        strip_paragraph_run_formatting(p)
    else:
        strip_ppr_for_style(p, keep_numpr=False)
        set_p_style(p, style_id)
        _add_numpr_zero(p)
        strip_paragraph_run_formatting(p)


def _apply_body(p: etree._Element, profile: TemplateProfile) -> None:
    original_jc = p.find(w("pPr") + "/" + w("jc"))
    has_drawing = paragraph_has_drawing(p)
    strip_ppr_for_style(p, keep_numpr=False)
    set_p_style(p, _style_id(profile, "body"))
    strip_paragraph_run_formatting(p)
    if has_drawing:
        ppr = ensure_ppr(p)
        spacing = w_el("spacing", before="0", after="0", line="240", lineRule="auto")
        ppr.append(spacing)
        # Keep image paragraphs centred if the author centred them.
        if original_jc is not None and original_jc.get(w("val")) in {"center", "right", "left"}:
            ppr.append(w_el("jc", val=original_jc.get(w("val"), "center")))


def _display_heading_text(plan: ParagraphPlan) -> str:
    text = plan.expected_text or plan.text
    if plan.template_number and not text.lstrip().startswith(plan.template_number):
        separator = "" if plan.template_number.endswith(("、", ".", "．")) else " "
        return plan.template_number + separator + text.lstrip()
    return text.strip()


def _check_citations(plans: Iterable[ParagraphPlan], reference_count: int) -> dict:
    pattern = re.compile(r"[\[［]\s*(\d+(?:\s*[-–—,，、]\s*\d+)*)\s*[\]］]")
    first_seen: list[int] = []
    cited: set[int] = set()
    out_of_order: list[int] = []
    for plan in plans:
        if plan.role in {"reference", "old_toc", "cover", "empty", "caption"} or plan.remove:
            continue
        for match in pattern.finditer(plan.text):
            body = match.group(1)
            for part in re.split(r"[,，、]", body):
                part = part.strip()
                if not part:
                    continue
                range_match = re.fullmatch(r"(\d+)\s*[-–—]\s*(\d+)", part)
                if range_match:
                    start, end = int(range_match.group(1)), int(range_match.group(2))
                    if end < start or end - start > 200:
                        continue
                    numbers = list(range(start, end + 1))
                elif part.isdigit():
                    numbers = [int(part)]
                else:
                    continue
                for number in numbers:
                    cited.add(number)
                    if number not in first_seen:
                        if number != len(first_seen) + 1:
                            out_of_order.append(number)
                        first_seen.append(number)
    nonexistent = sorted(number for number in cited if number < 1 or number > reference_count)
    unused = [number for number in range(1, reference_count + 1) if number not in cited]
    issues: list[dict] = []
    if nonexistent:
        issues.append(
            {
                "code": "citation_nonexistent",
                "message": "正文引用了不存在的参考文献编号：" + "、".join(str(n) for n in nonexistent),
            }
        )
    if unused:
        issues.append(
            {
                "code": "citation_unused",
                "message": "参考文献表中未被正文引用的条目：" + "、".join(str(n) for n in unused),
            }
        )
    if out_of_order:
        issues.append(
            {
                "code": "citation_order",
                "message": "正文中文献首次出现的顺序不是顺序编码制：" + "、".join(str(n) for n in out_of_order),
            }
        )
    if reference_count and not cited:
        issues.append(
            {
                "code": "citation_not_numeric",
                "message": "未检测到方括号数字引用（如 [1]）；如学校使用著者-出版年制，请忽略此项。",
            }
        )
    return {
        "reference_count": reference_count,
        "cited_count": len(cited),
        "first_appearance": first_seen,
        "unused": unused,
        "nonexistent": nonexistent,
        "out_of_order": out_of_order,
        "issues": issues,
    }


def _default_output_path(draft_path: Path) -> Path:
    candidate = draft_path.with_name(draft_path.stem + "-排版.docx")
    if not candidate.exists():
        return candidate
    for index in range(2, 1000):
        candidate = draft_path.with_name(f"{draft_path.stem}-排版-{index}.docx")
        if not candidate.exists():
            return candidate
    raise RuntimeError("无法生成不重复的输出文件名")


def _validate_inputs(template_path: str | Path | None, draft_path: str | Path) -> tuple[Path | None, Path]:
    draft = Path(draft_path).expanduser().resolve()
    if not draft.exists():
        raise FileNotFoundError(f"论文稿不存在：{draft}")
    if draft.suffix.lower() not in {".docx"}:
        raise ValueError("只支持 .docx 论文稿；.doc / .wps 请先在 Word 或 WPS 中另存为 .docx")
    template: Path | None = None
    if template_path is not None:
        template = Path(template_path).expanduser().resolve()
        if not template.exists():
            raise FileNotFoundError(f"模板不存在：{template}")
        if template.suffix.lower() not in {".docx", ".dotx"}:
            raise ValueError("模板只支持 .docx 或 .dotx")
    return template, draft


def inspect_document(
    draft_path: str | Path,
    template_path: str | Path | None = None,
    *,
    toc_levels: int = 3,
    overrides: dict[str, str] | None = None,
) -> dict:
    """Return template styles and the rule-based structure of a draft."""
    with tempfile.TemporaryDirectory(prefix="thesisloom-inspect-") as td:
        template, draft = _validate_inputs(template_path, draft_path)
        if template is None:
            from .sample import create_builtin_template

            template = create_builtin_template(Path(td) / "builtin-template.docx")
        profile = analyze_template(template)
        doc = Document(str(draft))
        with zipfile.ZipFile(draft) as z:
            styles_root = read_zip_xml(z, "word/styles.xml")
            numbering_root = read_zip_xml(z, "word/numbering.xml")
        classification = classify_document(
            doc,
            styles_root,
            numbering_root,
            overrides=overrides,
            toc_levels=toc_levels,
        )
        return {
            "ok": True,
            "draft_path": str(draft),
            "template": profile.to_dict(),
            "summary": {
                "paragraphs": classification.paragraph_count,
                "tables": classification.table_count,
                "headings": sum(1 for p in classification.plans if p.is_heading),
                "captions": sum(1 for p in classification.plans if p.role == "caption"),
                "references": sum(1 for p in classification.plans if p.role == "reference"),
                "old_toc_entries": sum(1 for p in classification.plans if p.old_toc),
                "needs_review": sum(1 for w in classification.warnings if w.severity in {"warning", "error"}),
            },
            "warnings": [issue.to_dict() for issue in classification.warnings],
            "paragraphs": [
                {
                    "id": plan.id,
                    "role": plan.role,
                    "level": plan.heading_level,
                    "numbered": plan.numbered,
                    "number_text": plan.number_text,
                    "old_toc": plan.old_toc,
                    "text": plan.text,
                }
                for plan in classification.plans
            ],
        }


def format_thesis(
    template_path: str | Path | None,
    draft_path: str | Path,
    output_path: str | Path | None = None,
    options: FormatOptions | None = None,
    *,
    include_structure: bool = True,
) -> FormatReport:
    options = options or FormatOptions()
    template, draft = _validate_inputs(template_path, draft_path)
    if output_path is None:
        output = _default_output_path(draft)
    else:
        output = Path(output_path).expanduser().resolve()
        if output == draft:
            raise ValueError("输出路径不能与论文稿相同；原稿不会被覆盖")
        if template is not None and output == template:
            raise ValueError("输出路径不能与模板相同；模板不会被覆盖")
        output.parent.mkdir(parents=True, exist_ok=True)

    if options.cover != "draft":
        raise ValueError("本版本只支持 --cover draft（保留论文稿封面）；模板封面请先复制到论文稿")

    with tempfile.TemporaryDirectory(prefix="thesisloom-") as td:
        temp_dir = Path(td)
        if template is None:
            from .sample import create_builtin_template

            template = create_builtin_template(temp_dir / "builtin-template.docx")
        profile = analyze_template(template)
        original_doc = Document(str(draft))
        with zipfile.ZipFile(draft) as z:
            draft_styles = read_zip_xml(z, "word/styles.xml")
            draft_numbering = read_zip_xml(z, "word/numbering.xml")
        classification = classify_document(
            original_doc,
            draft_styles,
            draft_numbering,
            overrides=options.roles,
            toc_levels=options.toc_levels,
        )
        expected_tables = collect_tables(original_doc.element.body)

        working = temp_dir / "working.docx"
        profile = prepare_working_copy(draft, template, working, profile)
        doc = Document(str(working))
        with zipfile.ZipFile(working) as z:
            working_numbering = read_zip_xml(z, "word/numbering.xml")
        report_data = _apply_formatting(
            doc,
            classification,
            profile,
            options,
            working_numbering=working_numbering,
        )

        temp_output = output.with_name(output.name + ".tmp.docx")
        doc.save(str(temp_output))
        verification = verify_docx(
            temp_output,
            expected_texts=report_data["expected_texts"],
            expected_tables=expected_tables,
            require_toc=options.toc,
        )
        report = FormatReport(
            success=verification.passed,
            message="排版完成，已通过回读校验。" if verification.passed else "回读校验未通过，未写出最终文件。",
            output_path=str(output) if verification.passed else None,
            draft_path=str(draft),
            template_path=str(template) if template else None,
            options=options.to_dict(),
            template=profile.to_dict(),
            summary=report_data["summary"],
            style_map=report_data["style_map"],
            warnings=[issue.to_dict() for issue in report_data["warnings"]],
            caption_changes=report_data["caption_changes"],
            references=report_data["references"].to_dict(),
            citations=report_data["citations"],
            toc=report_data["toc"],
            verification=verification.to_dict(),
            structure=report_data["structure"] if include_structure else [],
        )
        if verification.passed:
            if output.exists():
                output.unlink()
            temp_output.replace(output)
            if options.word_fields:
                from .fields import update_fields_with_word

                field_result = update_fields_with_word(output)
                report.summary["word_fields_updated"] = field_result.ok
                if field_result.ok:
                    after = verify_docx(
                        output,
                        expected_texts=report_data["expected_texts"],
                        expected_tables=expected_tables,
                        require_toc=options.toc,
                    )
                    report.verification = after.to_dict()
                    report.success = after.passed
                    report.message = "排版完成，已由本机 Word 更新目录页码与域，并通过回读校验。"
                else:
                    report.warnings.append(
                        {
                            "code": "word_fields_failed",
                            "message": "Word 域刷新未成功：" + field_result.message,
                            "paragraph_id": "",
                            "text": "",
                            "severity": "warning",
                        }
                    )
        else:
            report.message += " 校验详情见 verification。"
            try:
                temp_output.unlink(missing_ok=True)
            except OSError:
                pass
        return report


def _apply_formatting(
    doc,
    classification: Classification,
    profile: TemplateProfile,
    options: FormatOptions,
    *,
    working_numbering: etree._Element | None,
) -> dict:
    body = doc.element.body
    children = list(body)
    plans = classification.plans
    plan_by_index = classification.plan_by_index()
    warnings = list(classification.warnings)
    modules = options.modules

    # Remove old TOC content and empty paragraphs first.
    for idx in classification.toc_sdt_indices:
        if idx < len(children) and children[idx].getparent() is body:
            body.remove(children[idx])
    removed_old_toc = len(classification.toc_sdt_indices)
    for plan in plans:
        if not plan.remove:
            continue
        if plan.role == "old_toc":
            removed_old_toc += 1
        elem = children[plan.orig_index]
        if elem.getparent() is body:
            body.remove(elem)

    toc_title_plan = next((plan for plan in plans if plan.role == "toc_title" and not plan.remove), None)
    toc_title_elem = children[toc_title_plan.orig_index] if toc_title_plan else None
    inserted_toc_title = False

    # Strip old section breaks and, when restructuring headings, old manual
    # page breaks.  New sections are built after all text changes.
    for plan in plans:
        if plan.remove:
            continue
        elem = children[plan.orig_index]
        if elem.getparent() is not body or elem.tag != w("p"):
            continue
        ppr = elem.find(w("pPr"))
        if ppr is not None:
            for sect in list(ppr.findall(w("sectPr"))):
                ppr.remove(sect)
        if "headings" in modules and plan.role != "cover":
            _remove_page_breaks(elem)

    # Format all reference entries together so labels stay sequential.
    reference_plans = [plan for plan in plans if plan.role == "reference" and not plan.remove]
    ref_result = format_reference_list(
        [plan.text for plan in reference_plans],
        edition=options.edition,
        access_date=options.access_date,
    )
    reference_lines = {plan.id: item.line for plan, item in zip(reference_plans, ref_result.items)}

    chapter_counter = 0
    current_chapter = "1"
    caption_sequences: dict[str, int] = {}
    caption_changes: list[dict] = []
    numbering_converted = 0

    for plan in sorted(plans, key=lambda item: item.orig_index):
        if plan.remove:
            continue
        elem = children[plan.orig_index]
        if elem.getparent() is not body:
            continue
        plan.expected_text = plan.text
        role = plan.role

        if role in {"old_toc", "empty"}:
            continue
        if role == "cover":
            continue
        if role == "toc_title":
            apply_toc_title(elem, _style_id(profile, "toc_title"))
            plan.expected_text = paragraph_text(elem)
            continue
        if role in {"h1", "h2", "h3", "h4", "front_heading", "references_heading", "back_heading", "appendix_heading"}:
            if role == "h1":
                chapter_counter += 1
                current_chapter = str(chapter_counter)
                if options.caption_numbering != "continuous":
                    caption_sequences.clear()
            if "headings" in modules:
                _apply_heading(elem, plan, profile)
                if role in {"h1", "h2", "h3", "h4"} and plan.auto_numbered and not profile.heading_numbering_visible.get(role, False):
                    numbering_converted += 1
            plan.expected_text = paragraph_text(elem)
            continue
        if role == "body":
            if "body" in modules:
                _apply_body(elem, profile)
                if paragraph_is_blank(elem):
                    if elem.getparent() is body:
                        body.remove(elem)
                    plan.remove = True
                    plan.expected_text = ""
                    continue
            plan.expected_text = paragraph_text(elem)
            continue
        if role == "caption":
            if "captions" in modules:
                strip_ppr_for_style(elem, keep_numpr=False)
                set_p_style(elem, _style_id(profile, "caption"))
                strip_paragraph_run_formatting(elem)
                caption = plan.caption
                if caption is not None and not caption.unrecognized and not caption.is_continuation and caption.label:
                    field_name = caption.field_name or caption.label
                    caption_sequences[field_name] = caption_sequences.get(field_name, 0) + 1
                    expected, new_number = apply_caption(
                        elem,
                        caption,
                        chapter_number=current_chapter,
                        sequence=caption_sequences[field_name],
                        numbering=options.caption_numbering,
                        separator=options.caption_separator,
                    )
                    plan.expected_text = expected
                    if caption.old_number != new_number or paragraph_text(elem) != plan.text:
                        caption_changes.append(
                            {
                                "id": plan.id,
                                "label": caption.label,
                                "old_number": caption.old_number,
                                "new_number": new_number,
                                "renumbered": caption.old_number != new_number,
                                "old_text": plan.text,
                                "new_text": paragraph_text(elem),
                            }
                        )
                else:
                    plan.expected_text = paragraph_text(elem)
            continue
        if role == "reference":
            if "references" in modules and plan.id in reference_lines:
                strip_ppr_for_style(elem, keep_numpr=False)
                set_p_style(elem, _style_id(profile, "reference"))
                strip_paragraph_run_formatting(elem)
                line = reference_lines[plan.id]
                for child in list(elem):
                    if child.tag == w("pPr"):
                        continue
                    if child.tag in {w("bookmarkStart"), w("bookmarkEnd")}:
                        continue
                    elem.remove(child)
                elem.append(make_run(line))
                plan.expected_text = line
            continue

    # Tables keep their own formatting; only the inherited first-line indent
    # is cancelled when body formatting is requested.
    if "body" in modules:
        for tbl in body.findall(w("tbl")):
            for p in tbl.iter(w("p")):
                ppr = ensure_ppr(p)
                for existing in list(ppr.findall(w("ind"))):
                    ppr.remove(existing)
                ppr.append(w_el("ind", firstLine="0", firstLineChars="0"))

    # TOC: insert title if the draft did not have one, add bookmarks to all
    # included headings, then insert the TOC content control after the title.
    toc_count = 0
    toc_plans: list[ParagraphPlan] = []
    if options.toc:
        if toc_title_elem is None:
            body_starts = [
                children[plan.orig_index]
                for plan in plans
                if not plan.remove and plan.role in {"h1", "references_heading", "back_heading", "appendix_heading"}
            ]
            new_title = make_toc_title(_style_id(profile, "toc_title"))
            if body_starts:
                body_starts[0].addprevious(new_title)
            else:
                final = body.find(w("sectPr"))
                if final is not None:
                    final.addprevious(new_title)
                else:
                    body.append(new_title)
            toc_title_elem = new_title
            inserted_toc_title = True

        toc_plans = [
            plan
            for plan in plans
            if not plan.remove
            and plan.toc_level > 0
            and plan.role not in {"toc_title", "cover", "old_toc", "empty"}
            and children[plan.orig_index].getparent() is body
        ]
        toc_plans.sort(key=lambda item: item.orig_index)

        # Cached TOC text for template-numbered headings.
        if "headings" in modules:
            resolver = NumberingResolver(
                working_numbering,
                style_numpr_resolver(doc.styles.element),
            )
            heading_plans = [
                plan
                for plan in plans
                if not plan.remove
                and plan.heading_level > 0
                and plan.role != "toc_title"
                and children[plan.orig_index].getparent() is body
            ]
            heading_plans.sort(key=lambda item: item.orig_index)
            for plan in heading_plans:
                if plan.role not in {"h1", "h2", "h3", "h4"}:
                    continue
                if not profile.heading_numbering_visible.get(plan.role, False):
                    continue
                resolved = resolver.resolve_paragraph(children[plan.orig_index])
                if resolved and resolved.text:
                    plan.template_number = resolved.text

        allocator = BookmarkAllocator(body)
        entries: list[TocEntry] = []
        for plan in toc_plans:
            elem = children[plan.orig_index]
            bookmark = allocator.new_name()
            allocator.add_to_paragraph(elem, bookmark)
            plan.toc_bookmark = bookmark
            text = _display_heading_text(plan)
            if not text:
                continue
            plan.toc_entry_text = text
            entries.append(
                TocEntry(
                    text=text,
                    bookmark=bookmark,
                    level=plan.toc_level,
                    page="1",
                )
            )
        sdt = build_toc_sdt(entries, levels=options.toc_levels, style_ids=profile.style_ids)
        toc_title_elem.addnext(sdt)
        toc_count = len(entries)
    elif removed_old_toc:
        warnings.append(
            Issue(
                code="toc_removed",
                message="已移除旧目录；因指定了 --no-toc，未生成新目录。",
            )
        )

    # Build sections from the final element order.
    specs = _section_specs(body, children, plans)
    page_setup = _page_setup_element(profile)
    final_sect = body.find(w("sectPr"))
    current_children = [child for child in body if child.tag != w("sectPr")]
    # Insert section break paragraphs at the end of every section except the
    # final one.  The sectPr on a section describes how that section starts.
    for spec in specs[:-1]:
        last_elem = current_children[spec["end"] - 1]
        break_p = _make_section_break(page_setup, _start_type(spec, options))
        last_elem.addnext(break_p)
    if final_sect is None:
        final_sect = w_el("sectPr")
        body.append(final_sect)
    for child in list(final_sect):
        final_sect.remove(child)
    for child in _page_setup_element(profile):
        final_sect.append(child)
    _sect_set(final_sect, w_el("type", val=_start_type(specs[-1], options)))

    # Ensure odd/even headers are enabled in settings.
    settings = doc.settings.element
    for existing in list(settings.findall(w("evenAndOddHeaders"))):
        settings.remove(existing)
    settings.append(w_el("evenAndOddHeaders"))

    # Configure sections, headers, footers and page numbering.
    header_style = "Header" if "Header" in index_styles(doc.styles.element) else None
    footer_style = "Footer" if "Footer" in index_styles(doc.styles.element) else None
    header_text = options.header_text if options.header_text is not None else profile.header_text
    body_index = 0
    for index, spec in enumerate(specs):
        section = doc.sections[index]
        kind = spec["kind"]
        _set_section_type(section, _start_type(spec, options))
        section.different_first_page_header_footer = False

        # Empty first-page header/footer; titlePg is off, but clearing avoids
        # inheriting a template placeholder on a later manual edit.
        _clear_hf(section.first_page_header)
        _clear_hf(section.first_page_footer)

        if kind == "cover":
            _set_page_numbering(section, None, None)
            _clear_hf(section.header)
            _clear_hf(section.even_page_header)
            _clear_hf(section.footer)
            _clear_hf(section.even_page_footer)
            continue

        if kind == "front":
            _set_page_numbering(section, "upperRoman", 1)
            template_runs = _runs_text(header_text)
            _set_hf(section.header, template_runs, header_style)
            _set_hf(section.even_page_header, _runs_text(header_text), header_style)
        else:
            body_index += 1
            _set_page_numbering(section, "decimal", 1 if body_index == 1 else None)
            chapter_title = ""
            if spec.get("start_plan") is not None:
                chapter_title = _display_heading_text(spec["start_plan"])
            template_runs = _runs_text(header_text)
            if options.header == "chapter":
                chapter_runs = make_field_runs(
                    "STYLEREF 1 \\* MERGEFORMAT",
                    chapter_title or header_text,
                    dirty=True,
                )
                if options.chapter_header_on == "even":
                    odd_runs, even_runs = template_runs, chapter_runs
                else:
                    odd_runs, even_runs = chapter_runs, template_runs
            else:
                odd_runs = template_runs
                even_runs = _runs_text(header_text)
            _set_hf(section.header, odd_runs, header_style)
            _set_hf(section.even_page_header, even_runs, header_style)

        page_runs = make_field_runs("PAGE", "1", dirty=True)
        _set_hf(section.footer, page_runs, footer_style)
        _set_hf(section.even_page_footer, make_field_runs("PAGE", "1", dirty=True), footer_style)

    # Expected direct paragraph texts for the read-back content check.
    expected_texts: list[str] = []
    for plan in sorted(plans, key=lambda item: item.orig_index):
        if plan.remove or plan.role in {"old_toc", "empty"}:
            continue
        if plan.expected_text.strip():
            expected_texts.append(plan.expected_text)
    if inserted_toc_title:
        expected_texts.append("目录")

    # Warnings and report details.
    if removed_old_toc:
        warnings.append(
            Issue(
                code="old_toc_replaced",
                message=f"已移除旧目录内容（{removed_old_toc} 处），并用目录域重建。",
            )
        )
    if numbering_converted:
        warnings.append(
            Issue(
                code="numbering_converted",
                message=f"{numbering_converted} 个自动编号标题的编号已写成文字，因为模板标题样式不显示编号。",
            )
        )
    for item in ref_result.items:
        if "references" in modules and item.status != "formatted":
            warnings.append(
                Issue(
                    code="reference_kept",
                    message=f"参考文献 [{item.label}] 保留原文：{item.reason}",
                    text=item.original[:100],
                )
            )
    citations = _check_citations(plans, len(ref_result.items))
    for issue in citations["issues"]:
        warnings.append(Issue(code=issue["code"], message=issue["message"]))
    warnings.extend(scan_caption_references(plans))

    headings_count = sum(1 for plan in plans if plan.is_heading and not plan.remove)
    captions_count = sum(1 for plan in plans if plan.role == "caption" and not plan.remove)
    references_count = sum(1 for plan in plans if plan.role == "reference" and not plan.remove)
    paragraphs_count = sum(1 for plan in plans if not plan.remove and plan.expected_text.strip())
    fields_count = sum(
        1 for node in body.iter(w("fldChar")) if node.get(w("fldCharType")) == "begin"
    )
    summary = {
        "paragraphs": paragraphs_count,
        "headings": headings_count,
        "captions": captions_count,
        "references": references_count,
        "tables": classification.table_count,
        "sections": len(specs),
        "toc_entries": toc_count,
        "fields": fields_count,
        "removed_old_toc": removed_old_toc,
        "numbering_converted": numbering_converted,
        "caption_changes": len(caption_changes),
        "references_formatted": ref_result.formatted_count if "references" in modules else 0,
        "references_unchanged": ref_result.unchanged_count if "references" in modules else 0,
        "needs_review": sum(1 for issue in warnings if issue.severity in {"warning", "error"}),
    }
    style_map = {
        role: {
            "id": profile.style_ids.get(role, ""),
            "name": profile.style_names.get(role, ""),
        }
        for role in ("normal", "h1", "h2", "h3", "h4", "caption", "toc_title", "toc1", "toc2", "toc3", "reference")
        if role in profile.style_ids
    }
    structure = [
        {
            "id": plan.id,
            "role": plan.role,
            "level": plan.heading_level,
            "text": plan.text,
            "expected_text": plan.expected_text,
            "section": plan.section,
            "old_toc": plan.old_toc,
        }
        for plan in plans
        if plan.role not in {"body", "cover", "empty"}
    ]
    return {
        "warnings": warnings,
        "caption_changes": caption_changes,
        "references": ref_result,
        "citations": citations,
        "toc": {
            "enabled": options.toc,
            "levels": options.toc_levels,
            "entries": toc_count,
            "bookmarks": [plan.toc_bookmark for plan in toc_plans if plan.toc_bookmark],
        },
        "summary": summary,
        "style_map": style_map,
        "expected_texts": expected_texts,
        "structure": structure,
    }


def _start_type(spec: dict, options: FormatOptions) -> str:
    if spec["kind"] == "body":
        return options.chapter_start
    return "nextPage"


def _section_specs(body, original_children: list, plans: list[ParagraphPlan]) -> list[dict]:
    children = [child for child in body if child.tag != w("sectPr")]
    if not children:
        return [{"start": 0, "end": 0, "kind": "body", "start_plan": None}]
    position = {id(child): index for index, child in enumerate(children)}
    role_by_elem: dict[int, ParagraphPlan] = {}
    for plan in plans:
        if plan.remove:
            continue
        elem = original_children[plan.orig_index]
        if elem.getparent() is body:
            role_by_elem[id(elem)] = plan

    body_starts: list[int] = []
    front_starts: list[int] = []
    for elem in children:
        plan = role_by_elem.get(id(elem))
        if plan is None:
            continue
        pos = position[id(elem)]
        if plan.role in {"h1", "references_heading", "back_heading", "appendix_heading"}:
            body_starts.append(pos)
        elif plan.role in {"front_heading", "toc_title"}:
            front_starts.append(pos)

    # A newly inserted TOC title is not in the plans.
    for elem in children:
        if elem.tag != w("p"):
            continue
        if p_style(elem) == (role_by_elem.get(id(elem)).style_id if role_by_elem.get(id(elem)) else None):
            continue
        text = paragraph_text(elem).strip()
        if text == "目录" and _has_outline_suppressed(elem):
            pos = position[id(elem)]
            if pos not in front_starts:
                front_starts.append(pos)

    body_starts = sorted(set(body_starts))
    front_starts = sorted(set(front_starts))
    first_body = body_starts[0] if body_starts else None
    first_front = None
    if front_starts:
        candidate = front_starts[0]
        if first_body is None or candidate < first_body:
            first_front = candidate

    specs: list[dict] = []
    if first_body is not None:
        cover_end = first_front if first_front is not None and first_front < first_body else first_body
        if cover_end > 0:
            specs.append({"start": 0, "end": cover_end, "kind": "cover", "start_plan": None})
        if first_front is not None and first_front < first_body:
            specs.append({"start": first_front, "end": first_body, "kind": "front", "start_plan": None})
        for i, pos in enumerate(body_starts):
            end = body_starts[i + 1] if i + 1 < len(body_starts) else len(children)
            specs.append(
                {
                    "start": pos,
                    "end": end,
                    "kind": "body",
                    "start_plan": role_by_elem.get(id(children[pos])),
                }
            )
    elif first_front is not None:
        if first_front > 0:
            specs.append({"start": 0, "end": first_front, "kind": "cover", "start_plan": None})
        specs.append({"start": first_front, "end": len(children), "kind": "front", "start_plan": None})
    else:
        specs.append({"start": 0, "end": len(children), "kind": "body", "start_plan": None})
    if not specs:
        specs.append({"start": 0, "end": len(children), "kind": "body", "start_plan": None})
    return specs


def _has_outline_suppressed(p: etree._Element) -> bool:
    outline = p.find(w("pPr") + "/" + w("outlineLvl"))
    numpr = p.find(w("pPr") + "/" + w("numPr") + "/" + w("numId"))
    return outline is not None and val(outline) == "9" and numpr is not None and val(numpr) == "0"
