"""Data models shared by the formatter, CLI, web UI and MCP server."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Issue:
    code: str
    message: str
    paragraph_id: str = ""
    text: str = ""
    severity: str = "warning"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CaptionInfo:
    label: str
    title: str
    old_number: str | None = None
    new_number: str = ""
    field_name: str = ""
    is_continuation: bool = False
    unrecognized: bool = False
    raw_label: str = ""


@dataclass
class ParagraphPlan:
    id: str
    orig_index: int
    text: str
    role: str = "body"
    heading_level: int = 0
    numbered: bool = False
    number_text: str = ""
    manual_prefix: str = ""
    manual_prefix_len: int = 0
    auto_numbered: bool = False
    caption: CaptionInfo | None = None
    old_toc: bool = False
    remove: bool = False
    section: str = "body"
    toc_level: int = 0
    toc_bookmark: str = ""
    toc_entry_text: str = ""
    template_number: str = ""
    expected_text: str = ""
    style_id: str = ""
    style_name: str = ""

    @property
    def is_heading(self) -> bool:
        return self.role in {
            "h1",
            "h2",
            "h3",
            "h4",
            "front_heading",
            "references_heading",
            "back_heading",
            "appendix_heading",
        }

    @property
    def is_special_heading(self) -> bool:
        return self.role in {
            "front_heading",
            "references_heading",
            "back_heading",
            "appendix_heading",
        }

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["is_heading"] = self.is_heading
        return data


@dataclass
class FormatOptions:
    edition: str = "2025"
    caption_numbering: str = "chapter"
    caption_separator: str = "-"
    chapter_start: str = "nextPage"
    header: str = "chapter"
    chapter_header_on: str = "odd"
    header_text: str | None = None
    toc: bool = True
    toc_levels: int = 3
    cover: str = "draft"
    modules: set[str] = field(
        default_factory=lambda: {"headings", "body", "captions", "references"}
    )
    citations: str = "keep"
    roles: dict[str, str] = field(default_factory=dict)
    access_date: str | None = None
    output: str | None = None
    word_fields: bool = False

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["modules"] = sorted(self.modules)
        return data


@dataclass
class Classification:
    plans: list[ParagraphPlan] = field(default_factory=list)
    toc_sdt_indices: list[int] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)
    paragraph_count: int = 0
    table_count: int = 0
    body_child_count: int = 0
    toc_title_index: int | None = None
    first_body_h1_index: int | None = None
    first_structural_index: int | None = None

    def plan_by_index(self) -> dict[int, ParagraphPlan]:
        return {plan.orig_index: plan for plan in self.plans}


@dataclass
class FormatReport:
    success: bool
    message: str
    output_path: str | None = None
    draft_path: str = ""
    template_path: str = ""
    options: dict[str, Any] = field(default_factory=dict)
    template: dict[str, Any] = field(default_factory=dict)
    summary: dict[str, Any] = field(default_factory=dict)
    style_map: dict[str, Any] = field(default_factory=dict)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    caption_changes: list[dict[str, Any]] = field(default_factory=list)
    references: dict[str, Any] = field(default_factory=dict)
    citations: dict[str, Any] = field(default_factory=dict)
    toc: dict[str, Any] = field(default_factory=dict)
    verification: dict[str, Any] = field(default_factory=dict)
    structure: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
