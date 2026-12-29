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
    throw "uv.exe was not found. Run scripts\setup.ps1 first."
}

function Invoke-Uv {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$UvArgs)
    & $script:Uv @UvArgs
    if ($LASTEXITCODE -ne 0) {
        throw "uv $($UvArgs -join ' ') failed with exit code $LASTEXITCODE"
    }
}

$Uv = Find-Uv
$env:FRAUD_LLM_PROVIDER = "mock"
$env:AUDITOR_LLM_PROVIDER = "mock"
$env:PYTHONUTF8 = "1"
$env:FRAUD_WORKBENCH_ROOT = $Root

Write-Host "Generating synthetic Dataset 2..."
Invoke-Uv run --frozen python -m fraud_workbench generate-dataset2 --output data/generated/b2b_payments

Write-Host "Onboarding demo warehouse..."
Invoke-Uv run --frozen python -m fraud_workbench onboard `
    --path data/generated/b2b_payments `
    --output output/demo `
    --dataset-name b2b_payments `
    --accept-proposal

Write-Host "Running integrity gate..."
Invoke-Uv run --frozen python -m fraud_workbench integrity `
    --db output/demo/warehouse.duckdb `
    --schema-map output/demo/schema_map.yaml `
    --output output/demo

Write-Host "Running audited workflow offline..."
Invoke-Uv run --frozen python -m fraud_workbench run-workflow `
    --db output/demo/warehouse.duckdb `
    --schema-map output/demo/schema_map.yaml `
    --goal "Investigate the synthetic B2B payments data and propose rules for human review" `
    --runs-dir runs/demo `
    --max-retries 2

Write-Host ""
Write-Host "Demo warehouse: output/demo/warehouse.duckdb"
Write-Host "Schema map:     output/demo/schema_map.yaml"
Write-Host "Runs:           runs/demo"
Write-Host "MCP default DB is output/demo/warehouse.duckdb after this demo."
