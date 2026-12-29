#Requires -Version 5.1
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Find-Uv {
    $candidates = @(
        $env:UV,
        (Join-Path $env:USERPROFILE ".local\bin\uv.exe"),
        (Join-Path $env:USERPROFILE ".cargo\bin\uv.exe"),
        (Join-Path $env:LOCALAPPDATA "uv\uv.exe")
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path $candidate)) { return $candidate }
    }
    $cmd = Get-Command uv -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    throw "uv.exe was not found. Expected it at $env:USERPROFILE\.local\bin\uv.exe"
}

function Invoke-Uv {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$UvArgs)
    & $script:Uv @UvArgs
    if ($LASTEXITCODE -ne 0) {
        throw "uv $($UvArgs -join ' ') failed with exit code $LASTEXITCODE"
    }
}

$Uv = Find-Uv
$UvDir = Split-Path -Parent $Uv
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (-not $userPath) { $userPath = "" }
if ($userPath -notlike "*$UvDir*") {
    [Environment]::SetEnvironmentVariable("Path", ($userPath.TrimEnd(";") + ";" + $UvDir), "User")
    $env:Path = $UvDir + ";" + $env:Path
    Write-Host "Added $UvDir to the user PATH. Restart Claude Code after setup."
}

Write-Host "Using uv: $Uv"
Invoke-Uv python install 3.12
Invoke-Uv sync --frozen --extra dev --python 3.12
Invoke-Uv run --frozen python -m pytest
Write-Host ""
Write-Host "Setup complete."
Write-Host "Demo:  powershell -ExecutionPolicy Bypass -File .\scripts\demo.ps1"
Write-Host "Then open this folder in Claude Code and approve the fraud-workbench MCP server."
