$ErrorActionPreference = "Stop"

param(
    [Parameter(Mandatory=$true)]
    [string]$Server,

    [string]$RemotePath = "/opt/nonprofit-job-lead-monitor/reports/latest.md",

    [string]$OutDir = ".\downloaded_reports"
)

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$out = Join-Path $OutDir "latest_job_leads_$stamp.md"
scp -o BatchMode=yes "${Server}:${RemotePath}" $out
Write-Host "Downloaded latest report to: $out"
Get-Content -LiteralPath $out
