---
name: thesisloom
description: Format a thesis or dissertation (.docx) against a school Word template locally with ThesisLoom — heading and body styles, chapter sections, page numbers, odd/even headers with chapter titles, TOC and caption fields, and GB/T 7714 references. Use when the user asks for 毕业论文排版、论文格式调整、套学校模板、生成目录、分章页眉、题注编号 or 参考文献格式 (GB/T 7714).
---

# ThesisLoom：毕业论文按学校模板排版

ThesisLoom is a free, open-source, local-first formatter. It uses the `mcp__thesisloom__*` tools; no model calls, accounts, payments or telemetry are involved.

## Flow

1. `mcp__thesisloom__inspect_thesis_template` with the absolute `template_path` to see which styles the school template uses. If the user has no template, call `mcp__thesisloom__format_thesis_file` without `template_path` to use the built-in generic template.
2. `mcp__thesisloom__inspect_thesis_draft` with `draft_path` (and `template_path`) to get the recognised structure, warnings and paragraph IDs.
3. If any short title-like paragraphs were left as body text, pass `"roles": {"P039": "h2"}` to `format_thesis_file` (or tell the user to confirm). Ask the user which GB/T 7714 edition the school requires (2015 or 2025) if they have not said.
4. `mcp__thesisloom__format_thesis_file` with `draft_path`, `template_path`, `edition`, and optional `caption_numbering`, `header`, `chapter_start`, `toc_levels`, `roles`, `modules`, `word_fields`. It writes `<draft>-排版.docx` next to the draft by default and returns the full report plus the "仍需人工确认" warnings.
5. Report the output path, style mapping, warnings, and remind the user that TOC page numbers and chapter headers are Word fields: press **Yes** when Word asks to update fields, or use `Ctrl+A` then `F9` in WPS. On Windows, `word_fields: true` refreshes fields through the local Word installation.

## Rules

- Only `.docx` is supported; ask the user to save `.doc` / `.wps` as `.docx` first.
- Never modify the template or the draft; ThesisLoom writes a new file.
- If `success` is false (read-back verification failed), do not write the result by hand; report the failed checks.
- Results are a reference; the user must check against their school's formatting rules before submission.
