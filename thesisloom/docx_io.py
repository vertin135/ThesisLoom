"""Package-level preparation of a working DOCX.

The draft is the base package because it owns the images, equations, tables,
hyperlinks and other content.  The school template contributes styles,
theme, numbering definitions, page setup, header text and settings.  Keeping
the draft as the base avoids the most fragile part of a template-based merge:
re-creating every content relationship.
"""

from __future__ import annotations

import posixpath
import re
import zipfile
from copy import deepcopy
from pathlib import Path

from lxml import etree

from .ooxml import (
    CT_NS,
    REL_NS,
    R_NS,
    clone,
    ct,
    rel,
    w,
    w_el,
    xml_bytes,
)
from .styles import (
    TemplateProfile,
    collect_style_closure,
    ensure_role_styles,
    index_styles,
    merge_styles,
    read_zip_xml,
)

REL_NUMBERING = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering"
REL_THEME = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme"
REL_STYLES = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles"
REL_SETTINGS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings"
REL_DOCUMENT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"

CT_NUMBERING = "application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"
CT_THEME = "application/vnd.openxmlformats-officedocument.theme+xml"
CT_STYLES = "application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"
CT_SETTINGS = "application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"


def _parse(data: bytes | None) -> etree._Element | None:
    if data is None:
        return None
    try:
        return etree.fromstring(data)
    except etree.XMLSyntaxError:
        return None


def _rels_path(part: str) -> str:
    directory, filename = posixpath.split(part)
    return posixpath.join(directory, "_rels", filename + ".rels")


def _read_rels(parts: dict[str, bytes], part: str) -> etree._Element:
    data = parts.get(_rels_path(part))
    root = _parse(data)
    if root is None:
        root = etree.Element(rel("Relationships"), nsmap={None: REL_NS})
    return root


def _next_rel_id(rels_root: etree._Element) -> str:
    used = {node.get("Id", "") for node in rels_root}
    n = 1
    while f"rIdTL{n}" in used:
        n += 1
    return f"rIdTL{n}"


def _ensure_rel(rels_root: etree._Element, rel_type: str, target: str) -> None:
    for node in rels_root:
        if node.get("Type") == rel_type:
            node.set("Target", target)
            return
    node = etree.SubElement(rels_root, rel("Relationship"))
    node.set("Id", _next_rel_id(rels_root))
    node.set("Type", rel_type)
    node.set("Target", target)


def _ensure_override(content_types: etree._Element, part_name: str, content_type: str) -> None:
    part_name = "/" + part_name.lstrip("/")
    for node in content_types:
        if node.get("PartName") == part_name:
            node.set("ContentType", content_type)
            return
    node = etree.SubElement(content_types, ct("Override"))
    node.set("PartName", part_name)
    node.set("ContentType", content_type)


def _next_int_id(root: etree._Element, tag: str, attr: str, *, start: int = 1) -> int:
    highest = start - 1
    for node in root.findall(w(tag)):
        try:
            highest = max(highest, int(node.get(w(attr), "0")))
        except ValueError:
            continue
    return highest + 1


def merge_numbering(
    draft_root: etree._Element | None,
    template_root: etree._Element | None,
) -> tuple[etree._Element | None, dict[int, int]]:
    """Append template numbering definitions to the draft with new IDs."""
    if template_root is None:
        return draft_root, {}
    if draft_root is None:
        draft_root = w_el("numbering")
    num_map: dict[int, int] = {}
    abs_map: dict[int, int] = {}

    next_abs = _next_int_id(draft_root, "abstractNum", "abstractNumId", start=1)
    for offset, node in enumerate(template_root.findall(w("abstractNum"))):
        try:
            old = int(node.get(w("abstractNumId"), "-1"))
        except ValueError:
            continue
        new = next_abs + offset
        abs_map[old] = new
        copy = deepcopy(node)
        copy.set(w("abstractNumId"), str(new))
        # Picture bullets need media relationships; text bullets are a safe
        # fallback and keep the package self-contained.
        for pic_ref in copy.findall(".//" + w("lvlPicBulletId")):
            pic_ref.getparent().remove(pic_ref)
        draft_root.append(copy)

    next_num = _next_int_id(draft_root, "num", "numId", start=1)
    for offset, node in enumerate(template_root.findall(w("num"))):
        try:
            old = int(node.get(w("numId"), "-1"))
        except ValueError:
            continue
        new = next_num + offset
        num_map[old] = new
        copy = deepcopy(node)
        copy.set(w("numId"), str(new))
        ref = copy.find(w("abstractNumId"))
        if ref is not None:
            try:
                ref.set(w("val"), str(abs_map[int(ref.get(w("val"), "-1"))]))
            except (KeyError, ValueError):
                pass
        draft_root.append(copy)
    return draft_root, num_map


def remap_style_numbering(
    styles_root: etree._Element,
    style_ids: list[str],
    num_map: dict[int, int],
) -> None:
    records = index_styles(styles_root)
    for style_id in style_ids:
        record = records.get(style_id)
        if record is None:
            continue
        for num_id_node in record["element"].findall(
            w("pPr") + "/" + w("numPr") + "/" + w("numId")
        ):
            try:
                old = int(num_id_node.get(w("val"), "0"))
            except ValueError:
                continue
            if old == 0:
                continue
            if old in num_map:
                num_id_node.set(w("val"), str(num_map[old]))
            else:
                num_id_node.set(w("val"), "0")


def _add_update_fields(settings_root: etree._Element) -> None:
    for node in list(settings_root.findall(w("updateFields"))):
        settings_root.remove(node)
    node = w_el("updateFields", val="true")
    # updateFields is a top-level settings element; append is acceptable to
    # Word, but inserting near the end keeps it with the other calculation
    # settings.
    settings_root.append(node)
    for tag in ("documentProtection", "trackRevisions"):
        for node in list(settings_root.findall(w(tag))):
            settings_root.remove(node)
    for even in list(settings_root.findall(w("evenAndOddHeaders"))):
        settings_root.remove(even)
    settings_root.append(w_el("evenAndOddHeaders"))


def _zip_parts(path: str | Path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as z:
        return {name: z.read(name) for name in z.namelist()}


def prepare_working_copy(
    draft_path: str | Path,
    template_path: str | Path,
    working_path: str | Path,
    profile: TemplateProfile,
) -> TemplateProfile:
    draft_parts = _zip_parts(draft_path)
    template_parts = _zip_parts(template_path)

    draft_styles = _parse(draft_parts.get("word/styles.xml"))
    template_styles = _parse(template_parts.get("word/styles.xml"))
    if draft_styles is None:
        raise ValueError("论文稿缺少 word/styles.xml，文件可能已损坏")
    if template_styles is None:
        raise ValueError("模板缺少 word/styles.xml，文件可能已损坏")

    profile = ensure_role_styles(profile, template_styles, draft_styles)
    template_records = index_styles(template_styles)
    needed = collect_style_closure(template_records, profile.style_ids.values())
    profile = merge_styles(draft_styles, template_styles, profile)
    draft_parts["word/styles.xml"] = xml_bytes(draft_styles)

    template_numbering = _parse(template_parts.get("word/numbering.xml"))
    draft_numbering = _parse(draft_parts.get("word/numbering.xml"))
    merged_numbering, num_map = merge_numbering(draft_numbering, template_numbering)
    if merged_numbering is not None:
        remap_style_numbering(draft_styles, needed, num_map)
        draft_parts["word/styles.xml"] = xml_bytes(draft_styles)
        draft_parts["word/numbering.xml"] = xml_bytes(merged_numbering)
        if "word/_rels/document.xml.rels" in draft_parts:
            rels = _read_rels(draft_parts, "word/document.xml")
            _ensure_rel(rels, REL_NUMBERING, "numbering.xml")
            draft_parts["word/_rels/document.xml.rels"] = xml_bytes(rels)
        content_types = _parse(draft_parts.get("[Content_Types].xml"))
        if content_types is not None:
            _ensure_override(content_types, "word/numbering.xml", CT_NUMBERING)
            draft_parts["[Content_Types].xml"] = xml_bytes(content_types)

    # Theme: styles may refer to theme fonts and colours.
    template_theme_name = next(
        (name for name in template_parts if re.fullmatch(r"word/theme/theme\d+\.xml", name)),
        None,
    )
    draft_theme_name = next(
        (name for name in draft_parts if re.fullmatch(r"word/theme/theme\d+\.xml", name)),
        None,
    )
    if template_theme_name:
        target_name = draft_theme_name or template_theme_name
        draft_parts[target_name] = template_parts[template_theme_name]
        if not draft_theme_name:
            rels = _read_rels(draft_parts, "word/document.xml")
            _ensure_rel(rels, REL_THEME, posixpath.relpath(target_name, "word"))
            draft_parts["word/_rels/document.xml.rels"] = xml_bytes(rels)
            content_types = _parse(draft_parts.get("[Content_Types].xml"))
            if content_types is not None:
                _ensure_override(content_types, target_name, CT_THEME)
                draft_parts["[Content_Types].xml"] = xml_bytes(content_types)

    # Settings: template compatibility plus field update and odd/even headers.
    settings = _parse(template_parts.get("word/settings.xml"))
    if settings is None:
        settings = _parse(draft_parts.get("word/settings.xml"))
    if settings is not None:
        _add_update_fields(settings)
        draft_parts["word/settings.xml"] = xml_bytes(settings)
        if "word/_rels/document.xml.rels" in draft_parts:
            rels = _read_rels(draft_parts, "word/document.xml")
            _ensure_rel(rels, REL_SETTINGS, "settings.xml")
            draft_parts["word/_rels/document.xml.rels"] = xml_bytes(rels)
        content_types = _parse(draft_parts.get("[Content_Types].xml"))
        if content_types is not None:
            _ensure_override(content_types, "word/settings.xml", CT_SETTINGS)
            draft_parts["[Content_Types].xml"] = xml_bytes(content_types)

    working_path = Path(working_path)
    working_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(working_path, "w", zipfile.ZIP_DEFLATED) as out:
        for name, data in draft_parts.items():
            out.writestr(name, data)
    return profile
