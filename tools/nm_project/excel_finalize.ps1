# Пересчитывает формулы книги в Excel, сохраняет её и (если задан -Pdf) пишет PDF для просмотра вида.
#   powershell -File scripts/cleaning/excel_finalize.ps1 -Xlsx "<книга.xlsx>" [-Pdf "<файл.pdf>"]
# openpyxl пишет формулы без значений; после Excel значения итогов видны и pandas, и просмотрщикам.
param([Parameter(Mandatory = $true)][string]$Xlsx, [string]$Pdf = "")
$x = New-Object -ComObject Excel.Application
$x.Visible = $false
$x.DisplayAlerts = $false  # a hidden Excel must never wait for an answer
try {
    $wb = $x.Workbooks.Open($Xlsx)
    $x.CalculateFull()
    $wb.Save()
    if ($Pdf) { $wb.ExportAsFixedFormat(0, $Pdf) }
    $wb.Close($false)
    "ok"
}
finally { $x.Quit(); [System.Runtime.InteropServices.Marshal]::ReleaseComObject($x) | Out-Null }
