# AykoNotch - setup per Windows 11
# Crea/aggiorna la venv, installa le dipendenze e avvia AYKO in modalita' notch.
[CmdletBinding()]
param(
    [switch]$NoRun,
    [switch]$Dashboard,
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

function Write-Step([string]$Text) { Write-Host "==> $Text" -ForegroundColor Cyan }
function Fail([string]$Text) { Write-Host "ERRORE: $Text" -ForegroundColor Red; exit 1 }

if ($env:OS -ne "Windows_NT") {
    Write-Warning "Questo script e' pensato per Windows 11; su altri sistemi usa pip install -r requirements.txt."
}

# --- interprete Python ---
$candidates = @()
if ($Python) { $candidates += @($Python) }
$candidates += @("py -3.11", "py -3.12", "py -3.10", "py -3", "python")

$pythonCmd = $null
$pythonExe = $null
foreach ($candidate in $candidates) {
    $parts = $candidate -split " ", 2
    $exe = $parts[0]
    $pyArgs = @()
    if ($parts.Count -gt 1) { $pyArgs = $parts[1] -split " " }
    try {
        $version = (& $exe @pyArgs -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null | Select-Object -First 1)
        if ($LASTEXITCODE -eq 0 -and $version) {
            $major, $minor = $version.Trim().Split(".")
            if ([int]$major -ge 3 -and [int]$minor -ge 10) {
                $pythonCmd = $candidate
                $pythonExe = $exe
                Write-Step "Python $version trovato ($candidate)"
                break
            }
        }
    } catch { }
}
if (-not $pythonCmd) {
    Fail "Python 3.10+ non trovato. Installa Python da https://www.python.org/downloads/windows/ e riprova."
}

# --- venv ---
$venv = Join-Path $PSScriptRoot ".venv"
$venvPython = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path -LiteralPath $venvPython)) {
    Write-Step "Creo la virtual environment in .venv"
    $parts = $pythonCmd -split " ", 2
    $venvArgs = @("-m", "venv", $venv)
    if ($parts.Count -gt 1) { $venvArgs = ($parts[1] -split " ") + $venvArgs }
    & $parts[0] @venvArgs
    if ($LASTEXITCODE -ne 0) { Fail "Creazione della venv fallita." }
}

Write-Step "Aggiorno pip"
& $venvPython -m pip install --upgrade pip --quiet
if ($LASTEXITCODE -ne 0) { Fail "Aggiornamento di pip fallito." }

Write-Step "Installo le dipendenze (Windows 11: PyQt6, WebEngine, SMTC, WASAPI, icone)"
& $venvPython -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { Fail "Installazione delle dipendenze fallita. Controlla la connessione e riprova." }

if ($Dashboard) {
    & $venvPython -c "from pathlib import Path; import json; p=Path('config/settings.json'); d=json.loads(p.read_text(encoding='utf-8')); d['ui_mode']='dashboard'; p.write_text(json.dumps(d, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')"
}

Write-Step "Controllo del modello Vosk (opzionale, solo per la voce)"
if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot "model"))) {
    Write-Host "   La cartella model/ non c'e': la voce offline restera' disattivata, il notch funziona lo stesso." -ForegroundColor Yellow
}

if ($NoRun) {
    Write-Step "Setup completato. Avvio manuale: .\.venv\Scripts\python.exe src\main.py"
    exit 0
}

Write-Step "Avvio AYKO (notch). Chiudi con il pannello o Ctrl+C in questa finestra."
& $venvPython (Join-Path $PSScriptRoot "src\main.py")
