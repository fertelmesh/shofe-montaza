# M25.4a: što od Shofea radi uz Smart App Control (samo CI; ništa od ovoga nije u proizvodu).
#
#   pwsh tests/sac_windows.ps1 -Izlaz sac.json
#
# Shofe je već instaliran (instaliraj.ps1, jedan redak kao Marko). 1) potpisi: koje datoteke koje Shofe učitava nisu potpisane; 2) svaki dio
# bez pravila; 3) uključi pravilo Smart App Controla iz Windowsova predloška (isti sadržaj, bez uvjeta „samo na
# osobnim računalima”; ISG = Microsoftov oblak ugleda ostaje); 4) svaki dio opet + događaji 3077 (blokirano).
# Blokadu preuzetih .bat datoteka (oznaka „s interneta”) radi Windowsova ljuska, ne pravilo — to se ovdje ne može mjeriti.

param([Parameter(Mandatory = $true)][string]$Izlaz)

$ErrorActionPreference = "Continue"
$dst = Join-Path $env:USERPROFILE ".claude\skills\shofe-montaza"
$py = (Get-Content (Join-Path $dst "python.txt") -Raw -Encoding UTF8).Trim()
$env:PYTHONUTF8 = "1"
$env:PYTHONDONTWRITEBYTECODE = "1"
$r = [ordered]@{ windows = [Environment]::OSVersion.VersionString; python = (& $py -c "import sys; print(sys.version.split()[0])") }

$dijelovi = [ordered]@{ "python" = @($py, "-c", "import ssl, sqlite3, ctypes; print('OK')") }
foreach ($m in @("numpy", "PIL.Image", "cv2", "onnxruntime", "ctranslate2", "av", "tokenizers", "sherpa_onnx", "faster_whisper", "onnx_asr")) {
    $dijelovi[$m] = @($py, "-c", "import $m; print('OK')")
}
$dijelovi["ffmpeg"] = @("ffmpeg", "-hide_banner", "-f", "lavfi", "-i", "testsrc=d=1", "-f", "null", "-")
$dijelovi["node"] = @("node", "--version")
$chrome = Get-ChildItem (Join-Path $env:USERPROFILE ".cache") -Recurse -Include "chrome-headless-shell.exe", "chrome.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($chrome) { $dijelovi["chrome"] = @($chrome.FullName, "--headless", "--no-sandbox", "--disable-gpu", "--dump-dom", "about:blank") }
# kontrola: nepotpisan program koji Microsoftov oblak sigurno poznaje. Ne prođe li, oblak na runneru ne odgovara, pa
# je tablica gornja granica (što može biti blokirano), a ne ono što bi Marko vidio
$dijelovi["7-Zip (kontrola)"] = @("$env:ProgramFiles\7-Zip\7z.exe", "i")
$dijelovi["doctor"] = @($py, (Join-Path $dst "scripts\doctor.py"))

function Proba {
    $out = [ordered]@{}
    foreach ($ime in $dijelovi.Keys) {
        $n = $dijelovi[$ime]
        $global:LASTEXITCODE = -999
        try { $t = (& $n[0] @($n | Select-Object -Skip 1) 2>&1 | Out-String) } catch { $t = "$_" }
        $kod = $global:LASTEXITCODE
        $zadnji = @($t -split "`r?`n" | Where-Object { $_.Trim() })
        $broj = if ($ime -eq "doctor") { 20 } else { 2 }
        $out[$ime] = [ordered]@{ kod = $kod; ispis = (($zadnji | Select-Object -Last $broj) -join "`n") }
        Write-Host ("{0,-16} kod {1,-12} {2}" -f $ime, $kod, $out[$ime].ispis)
    }
    return $out
}

# --- 1) potpisi
$sp = & $py -c "import numpy, pathlib; print(pathlib.Path(numpy.__file__).parent.parent)"
$mape = [ordered]@{ paketi = $sp; ffmpeg = (Split-Path (Get-Command ffmpeg).Source); python = (Split-Path $py); node = (Split-Path (Get-Command node).Source) }
if ($chrome) { $mape["chrome"] = $chrome.DirectoryName }
$r.potpisi = [ordered]@{}
foreach ($k in $mape.Keys) {
    foreach ($f in Get-ChildItem $mape[$k] -Recurse -Include *.exe, *.dll, *.pyd -ErrorAction SilentlyContinue) {
        if ($k -eq "python" -and $f.FullName -like "*site-packages*") { continue }
        $grupa = if ($k -eq "paketi") { ($f.FullName.Substring($sp.Length + 1) -split "\\")[0] } else { $k }
        if (-not $r.potpisi[$grupa]) { $r.potpisi[$grupa] = [ordered]@{ datoteka = 0; nepotpisano = 0 } }
        $r.potpisi[$grupa].datoteka++
        if ((Get-AuthenticodeSignature $f.FullName).Status -ne "Valid") { $r.potpisi[$grupa].nepotpisano++ }
    }
}
Write-Host ($r.potpisi | ConvertTo-Json)

# --- 2) bez pravila
Write-Host "=== bez pravila"
$r.bez = Proba

# --- 3) pravilo
$predlozak = "$env:WINDIR\schemas\CodeIntegrity\ExamplePolicies\SmartAppControl.xml"
if (-not (Test-Path $predlozak)) { Write-Host "::error::nema $predlozak"; Get-ChildItem (Split-Path $predlozak); exit 1 }
$xml = Join-Path $env:RUNNER_TEMP "sac.xml"
[xml]$p = Get-Content $predlozak -Raw
$r.pravila = @($p.SiPolicy.Rules.Rule | ForEach-Object { $_.Option })
Write-Host ($r.pravila -join "`n")
foreach ($rule in @($p.SiPolicy.Rules.Rule)) {
    if ($rule.Option -match "Conditional Windows Lockdown|Audit Mode") { [void]$rule.ParentNode.RemoveChild($rule) }
}
$p.Save($xml)
Import-Module ConfigCI -UseWindowsPowerShell -ErrorAction SilentlyContinue
$id = powershell -NoProfile -Command "Set-CIPolicyIdInfo -FilePath '$xml' -PolicyName 'Shofe SAC proba' -ResetPolicyID; ConvertFrom-CIPolicy -XmlFilePath '$xml' -BinaryFilePath '$env:RUNNER_TEMP\sac.cip'"
Write-Host $id
& appidtel start
Start-Sleep 5
$od = Get-Date
& CiTool --update-policy "$env:RUNNER_TEMP\sac.cip" -json
Start-Sleep 10
$lp = & CiTool -lp -json | Out-String
$popis = ($lp | ConvertFrom-Json).Policies | Where-Object { $_.FriendlyName -like "*Shofe*" }
$r.pravilo = @{ ukljuceno = [bool]$popis.IsEnforced }
Write-Host ($popis | ConvertTo-Json)

# --- 4) s pravilom
Write-Host "=== s pravilom Smart App Controla"
$r.uz = Proba
$dog = @(Get-WinEvent -FilterHashtable @{ LogName = "Microsoft-Windows-CodeIntegrity/Operational"; StartTime = $od; Id = 3077, 3033 } -ErrorAction SilentlyContinue)
$r.blokirano = @($dog | ForEach-Object { ([xml]$_.ToXml()).Event.EventData.Data | Where-Object { $_.Name -in "File Name", "FileNameBuffer" } | ForEach-Object { $_.'#text' } } |
    ForEach-Object { ($_ -replace '^.*site-packages\\', '') } | Group-Object | Sort-Object Name | ForEach-Object { "$($_.Name)" })
Write-Host "blokirano: $($r.blokirano.Count)"
$r.blokirano | Select-Object -First 80 | ForEach-Object { Write-Host "  $_" }
# --- 5) što Marko vidi: ista instalacija kad je Smart App Control uključen (stanje u registru + pravilo)
$k = "HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy"
if (-not (Test-Path $k)) { New-Item $k -Force | Out-Null }
New-ItemProperty $k -Name VerifiedAndReputablePolicyState -Value 1 -PropertyType DWord -Force | Out-Null
$t = (& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $dst "install.ps1") 2>&1 | Out-String)
$r.instalacija = [ordered]@{ kod = $LASTEXITCODE; ispis = $t; traceback = ($t -match "Traceback") }
Write-Host "=== install.ps1 uz Smart App Control (kod $($r.instalacija.kod))"
Write-Host $t
$r | ConvertTo-Json -Depth 6 | Set-Content $Izlaz -Encoding UTF8

$t = @("## Smart App Control, Python $($r.python)", "", "Pravilo uključeno: $($r.pravilo.ukljuceno). Blokiranih datoteka: $($r.blokirano.Count).", "",
    "| Dio | nepotpisano | bez pravila | s pravilom |", "|---|---|---|---|")
foreach ($k in $r.bez.Keys) {
    $s = $r.potpisi[($k -split "\.")[0]]
    $t += "| $k | $(if ($s) { "$($s.nepotpisano) / $($s.datoteka)" } else { '—' }) | $($r.bez[$k].kod) | $($r.uz[$k].kod) |"
}
$t -join "`n" | Tee-Object -FilePath $env:GITHUB_STEP_SUMMARY -Append
"`ninstall.ps1 uz pravilo: kod $($r.instalacija.kod), traceback: $($r.instalacija.traceback)" | Add-Content $env:GITHUB_STEP_SUMMARY
Write-Host "SAC_PAKET $([Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes(($r | ConvertTo-Json -Depth 6 -Compress))))"
if (-not $r.pravilo.ukljuceno) { Write-Host "::error::pravilo nije uključeno"; exit 1 }
if ($r.instalacija.traceback -or $r.instalacija.kod -ne 3 -or $r.uz.doctor.kod -ne 3) {
    Write-Host "::error::blokada nije objašnjena (doctor $($r.uz.doctor.kod), install.ps1 $($r.instalacija.kod))"; exit 1
}
exit 0
