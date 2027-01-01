# ThesisLoom DSH Plugin

DeepSeek Harness bundle that connects the local ThesisLoom MCP server (`thesisloom mcp`) as `mcp__thesisloom__*`.

## Install

In DeepSeek Harness, open **Plugins → Add plugin** and select this `packages/harness` directory, or install from the [ThesisLoom repository](https://github.com/vertin135/ThesisLoom):

```bash
dsh plugin --profile web add ./ThesisLoom/packages/harness
```

Requires Python 3.10+ with `python-docx` and `lxml` (DSH's bundled primary Python runtime already includes both). On Windows, Microsoft Word is optional and only used when `word_fields: true` is passed to refresh cached TOC page numbers.

## Tools

- `mcp__thesisloom__inspect_thesis_template`
- `mcp__thesisloom__inspect_thesis_draft`
- `mcp__thesisloom__format_thesis_file`
- `mcp__thesisloom__format_references`
- `mcp__thesisloom__verify_thesis_docx`

All files stay on this computer; the plugin makes no network calls and sends no telemetry.
