# Обновляет оглавление и поля в собранном отчёте, сохраняет docx, считает страницы и таблицы, пишет PDF.
#   powershell -File scripts/report/word_finalize.ps1 -Docx "<путь к docx>"
param([Parameter(Mandatory = $true)][string]$Docx)
$pdf = [System.IO.Path]::ChangeExtension($Docx, ".pdf")
$w = New-Object -ComObject Word.Application
$w.Visible = $false
$w.DisplayAlerts = 0  # no dialogs: a hidden Word must never wait for an answer
try {
    $d = $w.Documents.Open($Docx, $false, $false)
    foreach ($t in $d.TablesOfContents) { $t.Update() }
    $d.Fields.Update() | Out-Null
    $d.Repaginate()
    foreach ($t in $d.TablesOfContents) { $t.Update() }
    $pages = $d.ComputeStatistics(2)
    $tables = $d.Tables.Count
    $pics = $d.InlineShapes.Count
    $d.Save()
    $d.ExportAsFixedFormat($pdf, 17)
    $d.Close($false)
    "pages=$pages tables=$tables pictures=$pics"
}
finally { $w.Quit() }
