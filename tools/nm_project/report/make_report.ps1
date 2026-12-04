# Полная сборка черновика заключительного отчёта по шагам.
#   powershell -File scripts/report/make_report.ps1
# 1) Markdown -> docx по ГОСТ 7.32 (python) во временной папке, 2) Word: оглавление, поля, PDF,
# 3) автор и «кем сохранён», 4) копия готовых docx и pdf в docs/report.
# Word работает с копией во временной папке: если его пришлось закрыть принудительно, он запоминает
# путь файла и при следующем открытии того же пути ждёт ответа на скрытый вопрос о восстановлении.
# Число страниц в реферате подставляется из подсчёта Word, поэтому сборка идёт дважды.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$md = Join-Path $root "docs\report\261204_заключительный_отчёт_НИР.md"
$out = Join-Path $root "docs\report\261204 Заключительный отчёт НИР (черновик).docx"
$work = Join-Path $env:TEMP ("report_" + (Get-Date -Format "yyyyMMdd_HHmmss"))
New-Item -ItemType Directory -Force $work | Out-Null
Copy-Item (Join-Path $root "docs\report\261129_блок-схема.png") $work
$utf8 = New-Object System.Text.UTF8Encoding $false
$text = [System.IO.File]::ReadAllText($md, [System.Text.Encoding]::UTF8)
$src = Join-Path $work "report.md"
$docx = Join-Path $work "report.docx"

function Build([string]$pages) {
    [System.IO.File]::WriteAllText($src, $text.Replace("@PAGES@", $pages), $utf8)
    & python -X utf8 -W ignore (Join-Path $root "scripts\report\build_report_gost.py") $src $docx | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "build failed" }
    $job = Start-Job -ScriptBlock { param($f, $p) & powershell -NoProfile -ExecutionPolicy Bypass -File $p -Docx $f } -ArgumentList $docx, (Join-Path $root "scripts\report\word_finalize.ps1")
    if (-not (Wait-Job $job -Timeout 300)) { Stop-Job $job; throw "Word did not finish in 5 minutes" }
    $r = Receive-Job $job
    Remove-Job $job -Force
    & python -I -X utf8 (Join-Path $root "scripts\report\fix_core_props.py") $docx | Out-Null
    return ($r -join " ")
}

$r1 = Build "00"
$pages = [regex]::Match($r1, "pages=(\d+)").Groups[1].Value
$r2 = Build $pages
Copy-Item $docx $out -Force
Copy-Item ([System.IO.Path]::ChangeExtension($docx, ".pdf")) ([System.IO.Path]::ChangeExtension($out, ".pdf")) -Force
"first: $r1 | final: $r2 | pages in abstract: $pages"
