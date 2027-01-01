"""Optional field refresh using the locally installed Microsoft Word.

The formatter writes standard Word fields with cached results so the file is
usable without Word.  On Windows with Word installed, this helper can ask Word
to update TOC page numbers, header STYLEREF fields and caption SEQ fields,
giving accurate cached values even before the user opens the document.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass
class FieldUpdateResult:
    ok: bool
    method: str = ""
    message: str = ""

    def to_dict(self) -> dict:
        return {"ok": self.ok, "method": self.method, "message": self.message}


_PS_SCRIPT = r"""
param([string]$Path)
$ErrorActionPreference = 'Stop'
$word = $null
$doc = $null
try {
    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.DisplayAlerts = 0
    $doc = $word.Documents.Open($Path, $false, $false)
    $doc.Fields.Update() | Out-Null
    for ($i = 1; $i -le $doc.Sections.Count; $i++) {
        $sec = $doc.Sections.Item($i)
        foreach ($kind in @(1, 2, 3)) {
            foreach ($hf in @($sec.Headers.Item($kind), $sec.Footers.Item($kind))) {
                if ($hf.Range.Fields.Count -gt 0) { $hf.Range.Fields.Update() | Out-Null }
            }
        }
    }
    foreach ($toc in $doc.TablesOfContents) { $toc.Update() | Out-Null }
    $doc.Repaginate()
    $doc.Save()
    [Console]::WriteLine('{"ok":true,"method":"word-com","message":"Word fields updated"}')
} catch {
    [Console]::WriteLine((@{ok=$false;method='word-com';message=$_.Exception.Message} | ConvertTo-Json -Compress))
    exit 1
} finally {
    if ($doc -ne $null) { $doc.Close(0) }
    if ($word -ne $null) { $word.Quit() }
}
"""


def update_fields_with_word(path: str | Path) -> FieldUpdateResult:
    path = Path(path).expanduser().resolve()
    if sys.platform != "win32":
        return FieldUpdateResult(False, "none", "Word 域刷新仅支持 Windows 上的 Microsoft Word")
    pwsh = shutil.which("pwsh") or shutil.which("powershell")
    if not pwsh:
        return FieldUpdateResult(False, "none", "未找到 PowerShell，无法调用 Word 刷新域")
    ps_path = path.with_suffix(".refresh-fields.ps1")
    ps_path.write_text(_PS_SCRIPT, encoding="utf-8")
    try:
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(ps_path), "-Path", str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )
        output = (proc.stdout or "").strip().splitlines()
        for line in reversed(output):
            try:
                data = json.loads(line)
                return FieldUpdateResult(
                    ok=bool(data.get("ok")),
                    method=str(data.get("method", "word-com")),
                    message=str(data.get("message", "")),
                )
            except json.JSONDecodeError:
                continue
        return FieldUpdateResult(
            False,
            "word-com",
            (proc.stderr or proc.stdout or "Word 域刷新失败").strip()[:400],
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return FieldUpdateResult(False, "word-com", str(exc))
    finally:
        try:
            ps_path.unlink(missing_ok=True)
        except OSError:
            pass
