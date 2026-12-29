#Requires -Version 5.1
# Launch the fraud-workbench MCP server. Do not write to stdout.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
if ($env:CLAUDE_PROJECT_DIR -and $env:CLAUDE_PROJECT_DIR -notlike '*${*') {
    if (Test-Path (Join-Path $env:CLAUDE_PROJECT_DIR "pyproject.toml")) {
        $Root = $env:CLAUDE_PROJECT_DIR
    }
}

function Find-Uv {
    $candidates = @(
        $env:UV,
        $env:UV_BIN,
        (Join-Path $env:USERPROFILE ".local\bin\uv.exe"),
        (Join-Path $env:USERPROFILE ".cargo\bin\uv.exe"),
        (Join-Path $env:LOCALAPPDATA "uv\uv.exe")
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path $candidate)) { return $candidate }
    }
    $cmd = Get-Command uv.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $cmd = Get-Command uv -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    [Console]::Error.WriteLine("uv.exe was not found. Run scripts\setup.ps1, then restart Claude Code.")
    exit 1
}

$Uv = Find-Uv
$env:FRAUD_WORKBENCH_ROOT = $Root
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
if (-not $env:FRAUD_LLM_PROVIDER) { $env:FRAUD_LLM_PROVIDER = "mock" }
if (-not $env:AUDITOR_LLM_PROVIDER) { $env:AUDITOR_LLM_PROVIDER = "mock" }
if (-not $env:FRAUD_WORKBENCH_DB) { $env:FRAUD_WORKBENCH_DB = "output/demo/warehouse.duckdb" }

Set-Location $Root
& $Uv run --frozen --directory $Root python -m fraud_workbench mcp-serve
exit $LASTEXITCODE
