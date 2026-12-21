# Shofe montaža - instalacija za Windows
# Pokreni dvoklikom na INSTALIRAJ.bat (ili: powershell -ExecutionPolicy Bypass -File install.ps1)

$ErrorActionPreference = "Continue"
$src = Split-Path -Parent $MyInvocation.MyCommand.Path
$dst = Join-Path $env:USERPROFILE ".claude\skills\shofe-montaza"

Write-Host ""
Write-Host "=== Shofe montaza - instalacija ===" -ForegroundColor Yellow

# 1) Kopiraj skill tamo gdje ga Claude nalazi
New-Item -ItemType Directory -Force -Path $dst | Out-Null
if ((Resolve-Path $src).Path.TrimEnd("\") -ieq (Resolve-Path $dst).Path.TrimEnd("\")) {
    Write-Host "[1/5] Skill je vec u $dst"      # doctor.py --popravi pokrece instaliranu kopiju
} else {
    # upute\ se zamijeni cijela: poglavlje koje je nova inacica preimenovala ili izbacila ne smije ostati uz nova
    $stare = Join-Path $dst "upute"
    if ((Test-Path (Join-Path $src "upute")) -and (Test-Path $stare)) { Remove-Item $stare -Recurse -Force }
    Get-ChildItem -Path $src -Exclude "INSTALIRAJ.bat" | Copy-Item -Destination $dst -Recurse -Force
    Write-Host "[1/5] Skill kopiran u $dst"
}

function Test-Cmd($name) { return [bool](Get-Command $name -ErrorAction SilentlyContinue) }

function Osvjezi-Path {
    # sto je winget upravo dodao u PATH, vidi se odmah, ne tek u novom prozoru
    $ima = @($env:Path -split ";")
    foreach ($gdje in @("Machine", "User")) {
        foreach ($m in @([Environment]::GetEnvironmentVariable("Path", $gdje) -split ";")) {
            if ($m -and ($ima -notcontains $m)) { $env:Path += ";$m"; $ima += $m }
        }
    }
}

# 2) Python: podrzana verzija, ne bilo koja. `python` zna biti najnoviji, za koji jos nema svih paketa
#    (3.15: onnxruntime), a u Microsoft Storeu postoji i lazni. Isti popis: scripts\python_izbor.py (PODRZANI).
$podrzani = @("3.14", "3.13", "3.12", "3.11")
$zapis = Join-Path $dst "python.txt"

function Test-Python($exe, [string[]]$arg = @()) {
    # radi li, je li podrzane verzije i 64-bitan
    if (-not $exe -or -not (Test-Cmd $exe)) { return $false }
    $upit = "import sys; print('SHOFE', '%d.%d' % sys.version_info[:2], sys.maxsize.bit_length())"
    try { $o = (& $exe @arg -c $upit 2>$null) -join " " } catch { return $false }
    if ($LASTEXITCODE -ne 0) { return $false }
    return ($o -match "SHOFE (\d+\.\d+) 63") -and ($podrzani -contains $Matches[1])
}

function Find-Python {
    # -> @(program, argumenti...) ili prazno. Prvo onaj koji Shofe vec koristi (u njemu su paketi), pa `python`
    # ako je podrzan, pa ostali instalirani (py -3.14 ... -3.11 i uobicajene mape)
    if (Test-Path $zapis) {
        $z = "$(Get-Content $zapis -Raw -Encoding UTF8)".Trim()
        if (Test-Python $z) { return @($z) }
    }
    if (Test-Python "python") { return @("python") }
    foreach ($v in $podrzani) {
        if (Test-Python "py" @("-$v")) { return @("py", "-$v") }
        $bez = $v -replace "\.", ""
        foreach ($p in @("$env:LOCALAPPDATA\Programs\Python\Python$bez\python.exe",
                "$env:LOCALAPPDATA\Python\pythoncore-$v-64\python.exe", "$env:ProgramFiles\Python$bez\python.exe")) {
            if (Test-Python $p) { return @($p) }
        }
    }
    return @()
}

$nadjen = @(Find-Python)
if (-not $nadjen) {
    $novi = $podrzani[0]
    if (Test-Cmd "pymanager") {
        # Python install manager (python.org): doda podrzanu verziju uz postojecu
        Write-Host "[2/5] Instaliram Python $novi (uz postojeci)..."
        & pymanager install -y $novi | Out-Host
        $nadjen = @(Find-Python)
    }
    if (-not $nadjen -and (Test-Cmd "winget")) {
        Write-Host "[2/5] Instaliram Python $novi..."
        winget install -e --id "Python.Python.$novi" --source winget --scope user --accept-source-agreements --accept-package-agreements | Out-Host
        Osvjezi-Path
        $nadjen = @(Find-Python)
    }
}
if (-not $nadjen) {
    Write-Host ""
    Write-Host "Shofe treba Python $($podrzani[-1])-$($podrzani[0]) (64-bitni), a nije ga uspio sam instalirati." -ForegroundColor Red
    Write-Host "Skini Python $($podrzani[0]) s https://www.python.org/downloads/windows/ (Windows installer 64-bit)," -ForegroundColor Red
    Write-Host "instaliraj ga (postojeci Python moze ostati) i opet pokreni INSTALIRAJ.bat." -ForegroundColor Red
    exit 1
}
$py = $nadjen[0]
$pyArg = @($nadjen | Select-Object -Skip 1)
# zapamti ga: Shofeove skripte se same prebace na njega (scripts\python_izbor.py)
$opis = (& $py @pyArg -X utf8 (Join-Path $dst "scripts\python_izbor.py") --zapisi) -join " "
Write-Host "[2/5] $opis"

# Smart App Control (Windows 11): 1 = ukljucen, 2 = proba. Samo javi; sto je stvarno blokirano pokaze doctor.py.
$sac = (Get-ItemProperty "HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy" -ErrorAction SilentlyContinue).VerifiedAndReputablePolicyState
if ($sac -eq 1) {
    Write-Host "Napomena: na ovom Windowsu je ukljucen Smart App Control. Zna blokirati dijelove Shofea; provjera je na kraju." -ForegroundColor Yellow
}

# 3) ffmpeg
if (-not (Test-Cmd "ffmpeg")) {
    Write-Host "[3/5] Instaliram ffmpeg..."
    winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements
    Osvjezi-Path
} else {
    Write-Host "[3/5] ffmpeg postoji"
}

# 4) Python paketi (transkripcija itd.) iz requirements.txt
Write-Host "[4/5] Instaliram Python pakete (lokalna transkripcija)..."
& $py @pyArg -m pip install --upgrade --quiet --disable-pip-version-check --no-warn-script-location -r (Join-Path $dst "requirements.txt")
$pip = $LASTEXITCODE

# 5) HTML grafika: Node.js LTS + HyperFrames (nije nuzno za montazu; bez toga video izade bez grafike)
if (-not (Test-Cmd "node")) {
    Write-Host "[5/5] Instaliram Node.js LTS (za HTML grafiku)..."
    winget install -e --id OpenJS.NodeJS.LTS --accept-source-agreements --accept-package-agreements
    Osvjezi-Path
} else {
    Write-Host "[5/5] Node.js postoji"
}
& $py @pyArg (Join-Path $dst "scripts\grafika.py") instaliraj
if ($LASTEXITCODE -ne 0) {
    Write-Host "HTML grafika jos nije spremna (montaza radi i bez nje). Kasnije: python scripts\grafika.py instaliraj" -ForegroundColor Yellow
}

Write-Host ""
& $py @pyArg (Join-Path $dst "scripts\doctor.py")
$doctor = $LASTEXITCODE
Write-Host ""
if ($doctor -eq 0) {
    Write-Host "Gotovo. Zatvori i ponovno otvori Claude desktop, otvori Code u mapi s klipovima i napisi: montiraj ovo" -ForegroundColor Green
} elseif ($doctor -eq 3) {
    # scripts\blokada.py (IZLAZ): doctor.py je gore ispisao sto uciniti; ponavljanje ne pomaze
    Write-Host "Instalirano je, ali Windows ne pusta dijelove Shofea (Smart App Control). Sto uciniti pise gore." -ForegroundColor Red
} elseif ($pip -ne 0) {
    # ponavljanje pomaze samo kad je kriv internet
    Write-Host "Nesto nedostaje: Python paketi se nisu instalirali (retci ERROR gore)." -ForegroundColor Red
    Write-Host "Provjeri internet i pokreni INSTALIRAJ.bat opet. Ako opet pise isto, slikaj ovaj prozor i posalji sliku Claudeu." -ForegroundColor Red
} else {
    Write-Host "Nesto nedostaje (vidi [!!] gore). Zatvori i ponovno otvori ovaj prozor pa pokreni INSTALIRAJ.bat jos jednom." -ForegroundColor Red
}
exit $doctor
