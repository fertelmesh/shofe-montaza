# M25.1 / M25.2: prva instalacija Shofea na čistom Windowsu, kao kod Marka (samo CI; ništa od ovoga nije u proizvodu).
#
#   pwsh tests/instalacija_windows.ps1 -Scenarij 3.15 -Izlaz rezultat.json
#
# Scenarij: "3.11" … "3.15" (stari puni instalater s python.org, samo za korisnika, „Add to PATH”, kao što ga
# većina ljudi instalira), "3.15+3.12" (prvo 3.12, pa 3.15 preko njega), "upravitelj" (Python install manager
# s python.org — ono što python.org od 3.14 preporučuje; `python` = najnoviji stabilni), "nema" (nikakav Python:
# install.ps1 ga mora sam instalirati wingetom).
#
# Koraci: sakrij Python runnera → instaliraj Python scenarija → novi PATH kao u novom prozoru → INSTALIRAJ.bat
# (Windows PowerShell 5.1, ulaz prazan pa `pause` prođe) → doctor.py iz INSTALIRANE kopije
# (%USERPROFILE%\.claude\skills\shofe-montaza) → dimni test: whisper tiny i Parakeet na klip2.mp4.
# Rezultat: JSON (izlazni kodovi, trajanja, zadnji retci koje Marko vidi, greške pipa) → tests/instalacija.py.

param(
    [Parameter(Mandatory = $true)][string]$Scenarij,
    [Parameter(Mandatory = $true)][string]$Izlaz,
    [string]$Klip = "",
    [string]$Modeli = ""   # samo za Parakeet: mapa modela iz predmemorije CI-ja (kod Marka %LOCALAPPDATA%\Shofe\modeli)
)

$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"   # Invoke-WebRequest bez trake je višestruko brži
$repo = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
if (-not $Klip) { $Klip = Join-Path $repo "tests\fixtures\klip2.mp4" }
$tmp = Join-Path $env:RUNNER_TEMP "instalacija"
New-Item -ItemType Directory -Force -Path $tmp | Out-Null
$prazno = Join-Path $tmp "prazno.txt"
Set-Content -Path $prazno -Value "" -NoNewline
$dst = Join-Path $env:USERPROFILE ".claude\skills\shofe-montaza"

$r = [ordered]@{
    scenarij = $Scenarij
    windows  = [Environment]::OSVersion.VersionString
    koraci   = [ordered]@{}
}

function Zapisi {
    $r | ConvertTo-Json -Depth 6 | Set-Content -Path $Izlaz -Encoding UTF8
}

function Zadnji($tekst, $n = 12) {
    $retci = @($tekst -split "`r?`n" | Where-Object { $_.Trim() -ne "" })
    if ($retci.Count -gt $n) { $retci = $retci[($retci.Count - $n)..($retci.Count - 1)] }
    return ($retci -join "`n")
}

# Pokreni program s praznim ulazom i rokom; → @{kod; s; ispis}. kod = "isteklo" kad ne završi u roku.
function Pokreni($ime, $exe, [string[]]$argumenti, $rokS = 1800) {
    $log = Join-Path $tmp "$ime.out.txt"
    $err = Join-Path $tmp "$ime.err.txt"
    $citiraj = $argumenti | ForEach-Object { if ($_ -match '\s' -and $_ -notmatch '^"') { "`"$_`"" } else { $_ } }
    $sat = [Diagnostics.Stopwatch]::StartNew()
    try {
        $p = Start-Process -FilePath $exe -ArgumentList $citiraj -NoNewWindow -PassThru `
            -RedirectStandardInput $prazno -RedirectStandardOutput $log -RedirectStandardError $err
    } catch {
        return @{ kod = "nije pokrenut"; s = 0; ispis = "$_" }
    }
    $null = $p.Handle   # bez ovoga ExitCode zna ostati prazan
    if ($p.WaitForExit($rokS * 1000)) { $kod = $p.ExitCode } else {
        & taskkill /T /F /PID $p.Id 2>$null | Out-Null
        $kod = "isteklo"
    }
    $sat.Stop()
    $ispis = ""
    foreach ($f in @($log, $err)) {
        if (Test-Path $f) { $ispis += [IO.File]::ReadAllText($f, [Text.Encoding]::UTF8) }
    }
    Write-Host "--- $ime (kod $kod, $([math]::Round($sat.Elapsed.TotalSeconds)) s) ---"
    Write-Host $ispis
    return @{ kod = $kod; s = [math]::Round($sat.Elapsed.TotalSeconds, 1); ispis = $ispis }
}

function Korak($ime, $rez, $dodatno = @{}) {
    $k = [ordered]@{ kod = $rez.kod; s = $rez.s; zadnji = (Zadnji $rez.ispis) }
    foreach ($x in $dodatno.Keys) { $k[$x] = $dodatno[$x] }
    $r.koraci[$ime] = $k
    Zapisi
}

# --- 1) Python runnera nestane (mapa i registar), kao da ga nikad nije bilo -------------------------------
$prije = @(Get-Command python, py -All -ErrorAction SilentlyContinue | ForEach-Object { $_.Source })
$alati = @()
foreach ($a in @("ffmpeg", "node")) {
    $c = Get-Command $a -ErrorAction SilentlyContinue
    if ($c) { $alati += (Split-Path -Parent $c.Source) }
}
$tc = Join-Path $env:RUNNER_TOOL_CACHE "Python"
if (Test-Path $tc) { Rename-Item $tc "Python_skriven_m25" -ErrorAction SilentlyContinue }
foreach ($k in @("HKCU:\Software\Python", "HKLM:\Software\Python", "HKLM:\Software\WOW6432Node\Python")) {
    if (Test-Path $k) { Remove-Item $k -Recurse -Force -ErrorAction SilentlyContinue }
}

function Novi-Path {
    # kao novi prozor: Machine + User iz registra; ffmpeg i Node ostaju (u CI-ju nisu u registru, kod Marka jesu)
    $m = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $u = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = (@($m, $u) + $alati | Where-Object { $_ }) -join ";"
}
Novi-Path
$r.python_runnera_prije = $prije
$r.python_nakon_skrivanja = @(Get-Command python, py -All -ErrorAction SilentlyContinue | ForEach-Object { $_.Source })
Zapisi

# --- 2) Python scenarija --------------------------------------------------------------------------------
$ftp = "https://www.python.org/ftp/python/"
function Nadji-Instalater($minor) {
    $popis = (Invoke-WebRequest $ftp -UseBasicParsing).Content
    $verzije = [regex]::Matches($popis, 'href="(' + [regex]::Escape($minor) + '\.\d+)/"') |
        ForEach-Object { $_.Groups[1].Value } | Sort-Object { [version]$_ } -Descending -Unique
    foreach ($v in $verzije) {
        $url = "$ftp$v/python-$v-amd64.exe"
        try {
            Invoke-WebRequest $url -Method Head -UseBasicParsing | Out-Null
            return @($v, $url)
        } catch { }
    }
    return @($null, $null)
}

function Instaliraj-Stari($minor) {
    $v, $url = Nadji-Instalater $minor
    if (-not $v) { return @{ kod = "nema instalatera"; s = 0; ispis = "nema python-$minor.x-amd64.exe na $ftp" } }
    $exe = Join-Path $tmp "python-$v-amd64.exe"
    Invoke-WebRequest $url -OutFile $exe -UseBasicParsing
    $rez = Pokreni "python-$v" $exe @("/quiet", "InstallAllUsers=0", "PrependPath=1", "Include_test=0",
        "Include_launcher=1", "InstallLauncherAllUsers=0", "/log", (Join-Path $tmp "python-$v-instalater.log")) 900
    $rez.ispis = "python-$v-amd64.exe → kod $($rez.kod)`n" + $rez.ispis
    $r.instalirano += @($v)
    return $rez
}

function Instaliraj-Upravitelj {
    $popis = (Invoke-WebRequest "$($ftp)pymanager/" -UseBasicParsing).Content
    $v = [regex]::Matches($popis, 'python-manager-(\d+\.\d+)\.msix"') | ForEach-Object { $_.Groups[1].Value } |
        Sort-Object { [version]$_ } -Descending | Select-Object -First 1
    if (-not $v) { return @{ kod = "nema instalatera"; s = 0; ispis = "nema python-manager-*.msix na $($ftp)pymanager/" } }
    $r.instalirano += @("pymanager $v")
    $msix = Join-Path $tmp "python-manager-$v.msix"
    Invoke-WebRequest "$($ftp)pymanager/python-manager-$v.msix" -OutFile $msix -UseBasicParsing
    $sat = [Diagnostics.Stopwatch]::StartNew()
    $ispis = ""
    $kod = 0
    try {
        Add-AppxPackage -Path $msix -ErrorAction Stop
        $ispis += "Add-AppxPackage python-manager-$v.msix: OK`n"
    } catch {
        # Windows Server bez MSIX-a: MSI istog upravitelja (bez Pythona u sebi)
        $ispis += "Add-AppxPackage nije uspio: $_`nPokušavam MSI`n"
        $msi = Join-Path $tmp "python-manager-$v.msi"
        Invoke-WebRequest "$($ftp)pymanager/python-manager-$v.msi" -OutFile $msi -UseBasicParsing
        $p = Start-Process msiexec -ArgumentList @("/i", "`"$msi`"", "/qn") -Wait -PassThru
        $kod = $p.ExitCode
        $ispis += "msiexec → $kod`n"
        $r.upravitelj_msi = $true
    }
    # stari „Python Launcher” iz slike runnera (C:\Windows\py.exe) zakloni novi `py` upravitelja; python.org kaže
    # da ga se makne (Installed Apps → Python Launcher) — Marko ga nema ako prije nije instalirao Python
    foreach ($f in @("py.exe", "pyw.exe")) {
        $stari = Join-Path $env:WINDIR $f
        if (Test-Path $stari) { Rename-Item $stari "$f.m25" -ErrorAction SilentlyContinue; $ispis += "maknut stari $stari`n" }
    }
    $wa = Join-Path $env:LOCALAPPDATA "Microsoft\WindowsApps"
    $bin = Join-Path $env:LOCALAPPDATA "Python\bin"
    Novi-Path
    foreach ($d in @($wa, $bin)) { if ($env:Path -notlike "*$d*") { $env:Path = "$d;$env:Path" } }
    # što bi Marko odgovorio na pitanja prvog pokretanja: „da” na sve (python.org: py install --configure -y)
    $cfg = Pokreni "py-configure" "py" @("install", "--configure", "-y") 600
    $ispis += "py install --configure -y → $($cfg.kod)`n$($cfg.ispis)"
    $sat.Stop()
    return @{ kod = $kod; s = [math]::Round($sat.Elapsed.TotalSeconds, 1); ispis = $ispis }
}

$r.instalirano = @()
switch -Regex ($Scenarij) {
    '^3\.\d+$' { $ins = Instaliraj-Stari $Scenarij }
    '^(3\.\d+)\+(3\.\d+)$' {
        $novi, $stari = $Matches[1], $Matches[2]   # Pokreni koristi -match i prepiše $Matches
        $prvi = Instaliraj-Stari $stari
        $ins = Instaliraj-Stari $novi
        $ins.ispis = $prvi.ispis + "`n" + $ins.ispis
        $ins.s += $prvi.s
    }
    '^upravitelj$' { $ins = Instaliraj-Upravitelj }
    '^nema$' { $ins = @{ kod = 0; s = 0; ispis = "bez Pythona" } }
    default { throw "nepoznat scenarij $Scenarij" }
}
if ($Scenarij -ne "upravitelj") { Novi-Path }
Korak "python" $ins
$r.python_na_path = @(Get-Command python, py -All -ErrorAction SilentlyContinue | ForEach-Object { $_.Source })
$pyl = Pokreni "py-popis" "py" @("-0p") 120
$r.py_popis = Zadnji $pyl.ispis 20
Zapisi

# --- 3) INSTALIRAJ.bat kao dvoklik (ulaz prazan → `pause` prođe) --------------------------------------------
# `python` na PATH-u prije dvoklika (Claudeove naredbe ga uzmu i poslije; u Storeu postoji i lažni)
$naPathu = $false
if (Get-Command python -ErrorAction SilentlyContinue) {
    $v = Pokreni "verzija-na-pathu" "python" @("-c", "import sys; print(sys.version.split()[0])") 300
    if ($v.kod -eq 0) { $naPathu = $true; $r.python_pathu = ($v.ispis -split "`r?`n")[0].Trim() }
}
$r.winget = [bool](Get-Command winget -ErrorAction SilentlyContinue)
$bat = Join-Path $repo "shofe-montaza\INSTALIRAJ.bat"
$ins = Pokreni "INSTALIRAJ" "cmd.exe" @("/c", "`"$bat`"") 2400
$pip = @($ins.ispis -split "`r?`n" | Where-Object {
        $_ -match 'ERROR:|No matching distribution|Could not find a version|requires a different Python|error:' } |
    Select-Object -First 8)
Korak "instaliraj" $ins @{
    pip_greske       = $pip
    kopija           = (Test-Path (Join-Path $dst "scripts\doctor.py"))
    crveno_nedostaje = ($ins.ispis -match "Nesto nedostaje")
    zeleno_gotovo    = ($ins.ispis -match "Gotovo\. Zatvori")
}

# --- 4) Python koji je install.ps1 uzeo: zapisan u python.txt instalirane kopije (M25.2) -------------------
$py = $null
$zapis = Join-Path $dst "python.txt"
if (Test-Path $zapis) {
    $py = (Get-Content $zapis -Raw -Encoding UTF8).Trim()
    $v = Pokreni "verzija-zapisanog" $py @("-c", "import sys; print(sys.version.split()[0]); print(sys.executable)") 300
    if ($v.kod -eq 0) { $r.python = ($v.ispis -split "`r?`n")[0].Trim(); $r.python_exe = ($v.ispis -split "`r?`n")[1].Trim() } else { $py = $null }
}
# naredba kakvu piše Claude: `python skripta` kad postoji (skripta se sama prebaci na zapisani), inače zapisani
$cmd = if ($naPathu) { "python" } else { $py }
$r.python_naredba = $cmd
Zapisi
if (-not $py) { Write-Host "Nema zapisanog Pythona nakon instalacije"; exit 0 }

# --- 4b) koji paket ne ide na `python` s PATH-a (pip --dry-run po paketu; requirements.txt + teške ovisnosti):
#         kad 3.15 dobije onnxruntime, ovdje se vidi → 3.15 u PODRZANI
$paketi = [ordered]@{}
foreach ($pk in @("numpy", "pillow", "opencv-python-headless", "sherpa-onnx", "onnxruntime", "ctranslate2", "av",
        "tokenizers", "faster-whisper", "onnx-asr")) {
    $d = Pokreni "pip-$pk" $cmd @("-m", "pip", "install", "--dry-run", "--quiet", "--disable-pip-version-check", $pk) 600
    $paketi[$pk] = if ($d.kod -eq 0) { "da" } else { (Zadnji $d.ispis 2) }
}
$r.paketi = $paketi
Zapisi

# --- 5) doctor.py iz instalirane kopije -------------------------------------------------------------------
$doc = Pokreni "doctor" $cmd @((Join-Path $dst "scripts\doctor.py")) 600
$nedostaje = @($doc.ispis -split "`r?`n" | Where-Object { $_ -match '^\[!!\]' })
$pyRedak = @($doc.ispis -split "`r?`n" | Where-Object { $_ -match '^\[(OK|!!)\] python:' })
Korak "doctor" $doc @{ nedostaje = $nedostaje; python = "$pyRedak"; traceback = ($doc.ispis -match "Traceback") }

# --- 6) dimni test iz instalirane kopije: whisper tiny, pa Parakeet (fp32, onnx-asr) -----------------------
function Rijeci($proj) {
    $t = Join-Path $proj "transcript.json"
    if (-not (Test-Path $t)) { return 0 }
    try { return @((Get-Content $t -Raw -Encoding UTF8 | ConvertFrom-Json).words).Count } catch { return 0 }
}
function Dim($ime, [string[]]$dodatno, $rokS) {
    $klipovi = Join-Path $tmp "klipovi-$ime"
    $proj = Join-Path $tmp "projekt-$ime"
    New-Item -ItemType Directory -Force -Path $klipovi | Out-Null
    Copy-Item $Klip $klipovi
    $p = Pokreni "prepare-$ime" $cmd @((Join-Path $dst "scripts\prepare.py"), $klipovi, "--out", $proj) 600
    if ($p.kod -ne 0) { Korak $ime $p @{ rijeci = 0; korak = "prepare.py" }; return }
    $t = Pokreni "transcribe-$ime" $cmd (@((Join-Path $dst "scripts\transcribe.py"), $proj) + $dodatno) $rokS
    Korak $ime $t @{ rijeci = (Rijeci $proj); korak = "transcribe.py" }
}
Dim "whisper" @("--model", "tiny", "--motor", "whisper") 900
if ($Modeli) { $env:SHOFE_MODELI = $Modeli }
Dim "parakeet" @("--motor", "parakeet", "--bez-mreze") 1800

Write-Host ($r | ConvertTo-Json -Depth 6)
exit 0
