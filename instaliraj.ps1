# Shofe: instalacija i nadogradnja jednim retkom (Windows PowerShell):
#
#   irm https://raw.githubusercontent.com/fertelmesh/shofe-montaza/main/instaliraj.ps1 | iex
#
# Skine najnoviji Shofe s GitHuba, raspakira samo mapu shofe-montaza u privremenu mapu i pokrene njezin install.ps1
# (isto sto i dvoklik na INSTALIRAJ.bat). Bez ZIP-a iz preglednika nema ni oznake "s interneta", zbog koje Windows
# INSTALIRAJ.bat zna zaustaviti. Datoteka mora ostati ASCII bez BOM-a (irm | iex), i bez `exit` (zatvorio bi prozor).

function Instaliraj-Shofe {
    $ErrorActionPreference = "Stop"
    $ProgressPreference = "SilentlyContinue"
    $grana = if ($env:SHOFE_GRANA) { $env:SHOFE_GRANA } else { "main" }
    $mapa = Join-Path ([IO.Path]::GetTempPath()) ("shofe-" + [Guid]::NewGuid().ToString("N").Substring(0, 8))
    $kod = 1
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
        New-Item -ItemType Directory -Force -Path $mapa | Out-Null
        $zip = Join-Path $mapa "shofe.zip"
        Write-Host "Skidam Shofe (oko 20 MB)..."
        Invoke-WebRequest "https://github.com/fertelmesh/shofe-montaza/archive/refs/heads/$grana.zip" -OutFile $zip -UseBasicParsing
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $arhiva = [IO.Compression.ZipFile]::OpenRead($zip)
        try {
            foreach ($f in $arhiva.Entries) {
                # <repozitorij>-<grana>/shofe-montaza/... ; mape (prazno ime) nastanu uz datoteke
                $dio = $f.FullName -split "/", 2
                if (-not $f.Name -or $dio[1] -notlike "shofe-montaza/*") { continue }
                $cilj = Join-Path $mapa ($dio[1] -replace "/", "\")
                New-Item -ItemType Directory -Force -Path (Split-Path -Parent $cilj) | Out-Null
                [IO.Compression.ZipFileExtensions]::ExtractToFile($f, $cilj, $true)
            }
        } finally { $arhiva.Dispose() }
        $ErrorActionPreference = "Continue"
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $mapa "shofe-montaza\install.ps1")
        $kod = $LASTEXITCODE
    } catch {
        Write-Host "Shofe nije skinut: $($_.Exception.Message)" -ForegroundColor Red
        Write-Host "Provjeri internet i pokreni isti redak opet." -ForegroundColor Red
    } finally {
        Remove-Item $mapa -Recurse -Force -ErrorAction SilentlyContinue
    }
    $global:LASTEXITCODE = $kod
}

Instaliraj-Shofe
