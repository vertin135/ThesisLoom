"""Minimal MCP (Model Context Protocol) server over stdio.

Implements the JSON-RPC 2.0 methods used by Claude Code, Cursor and other
MCP clients.  No external runtime dependencies, no network calls, no
licensing or telemetry checks.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from . import __version__
from .formatter import format_thesis, inspect_document
from .model import FormatOptions
from .references import format_reference_text
from .styles import analyze_template
from .verify import verify_docx


TOOLS: list[dict[str, Any]] = [
    {
        "name": "inspect_thesis_template",
        "description": "查看学校 Word 模板中各级标题、正文、题注和参考文献使用的样式，以及页眉文字。",
        "inputSchema": {
            "type": "object",
            "properties": {"template_path": {"type": "string", "description": "模板 .docx 绝对路径"}},
            "required": ["template_path"],
        },
    },
    {
        "name": "inspect_thesis_draft",
        "description": "识别论文稿的章节结构、题注、参考文献与潜在问题，不生成文件。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "draft_path": {"type": "string"},
                "template_path": {"type": "string", "description": "可选，学校模板 .docx"},
                "roles": {"type": "object", "description": "可选，按段落 ID 覆盖角色，如 {\"P024\": \"h2\"}"},
            },
            "required": ["draft_path"],
        },
    },
    {
        "name": "format_thesis_file",
        "description": "把论文稿套入学校 Word 模板，按章分节、生成目录与题注域、页码页眉和 GB/T 7714 参考文献，并回读校验。不修改原稿与模板。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "draft_path": {"type": "string"},
                "template_path": {"type": "string", "description": "可选，省略时使用内置通用模板"},
                "output_path": {"type": "string", "description": "可选，默认写在论文稿旁边"},
                "edition": {"type": "string", "enum": ["2015", "2025"]},
                "caption_numbering": {"type": "string", "enum": ["chapter", "continuous"]},
                "header": {"type": "string", "enum": ["chapter", "template"]},
                "chapter_start": {"type": "string", "enum": ["nextPage", "oddPage"]},
                "toc_levels": {"type": "integer", "enum": [1, 2, 3]},
                "roles": {"type": "object"},
                "modules": {"type": "array", "items": {"type": "string"}},
                "word_fields": {"type": "boolean", "description": "在 Windows 上用本机 Word 刷新目录页码"},
            },
            "required": ["draft_path"],
        },
    },
    {
        "name": "format_references",
        "description": "将参考文献文本按 GB/T 7714—2015 或 2025（顺序编码制）规范化。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "每行一条参考文献"},
                "edition": {"type": "string", "enum": ["2015", "2025"]},
            },
            "required": ["text"],
        },
    },
    {
        "name": "verify_thesis_docx",
        "description": "回读校验一个 .docx 的 ZIP、XML、关系、样式、编号、分节和域是否完整。",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
]


def _call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    try:
        if name == "inspect_thesis_template":
            profile = analyze_template(arguments["template_path"])
            return {"ok": True, "template": profile.to_dict()}
        if name == "inspect_thesis_draft":
            return inspect_document(
                arguments["draft_path"],
                arguments.get("template_path"),
                overrides=arguments.get("roles"),
            )
        if name == "format_thesis_file":
            opts = FormatOptions(
                edition=str(arguments.get("edition", "2025")),
                caption_numbering=str(arguments.get("caption_numbering", "chapter")),
                header=str(arguments.get("header", "chapter")),
                chapter_start=str(arguments.get("chapter_start", "nextPage")),
                toc_levels=int(arguments.get("toc_levels", 3)),
                roles=dict(arguments.get("roles") or {}),
                modules=set(arguments["modules"]) if arguments.get("modules") else FormatOptions().modules,
                word_fields=bool(arguments.get("word_fields", False)),
                output=arguments.get("output_path"),
            )
            report = format_thesis(
                arguments.get("template_path"),
                arguments["draft_path"],
                arguments.get("output_path"),
                opts,
                include_structure=False,
            )
            return report.to_dict()
        if name == "format_references":
            result = format_reference_text(arguments["text"], edition=arguments.get("edition", "2025"))
            return {"ok": True, "output": "\n".join(result.lines()), **result.to_dict()}
        if name == "verify_thesis_docx":
            return verify_docx(arguments["path"]).to_dict()
        raise ValueError(f"未知工具：{name}")
    except (FileNotFoundError, ValueError, OSError, KeyError) as exc:
        return {"ok": False, "message": str(exc), "isError": True}


def _handle(message: dict[str, Any]) -> dict[str, Any] | None:
    method = message.get("method")
    msg_id = message.get("id")
    params = message.get("params") or {}
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": params.get("protocolVersion", "2024-11-05"),
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "thesisloom", "version": __version__},
            },
        }
    if method in {"notifications/initialized", "initialized"}:
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        result = _call_tool(str(params.get("name", "")), dict(params.get("arguments") or {}))
        is_error = bool(result.get("isError"))
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2, default=str)}],
                "isError": is_error,
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    if msg_id is not None:
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"未知方法：{method}"}}
    return None


def serve_stdio() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        response = _handle(message)
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False, default=str) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(serve_stdio())
