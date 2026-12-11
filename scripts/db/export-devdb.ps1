# Export the shared dev database for teammates: collection stops, schedules and stop_arrivals.
# Raw GPS (vehicle_observations) is left out: it is large, and each teammate's worker collects live GPS.
# Data only, so a teammate's own migrations (alembic, run by the api container) define the tables.
#
# Usage, from the repo root, with `docker compose up -d` running:
#   powershell -ExecutionPolicy Bypass -File scripts\db\export-devdb.ps1 [-Out <file>]
# Share the file on the team Google Drive. Never commit it.
param([string]$Out)
$ErrorActionPreference = 'Stop'

function Invoke-Native([string]$What, [scriptblock]$Cmd) {
    & $Cmd
    if ($LASTEXITCODE -ne 0) { throw "$What failed (exit $LASTEXITCODE)" }
}

$rev = (docker compose exec -T db sh -c 'echo ''select version_num from alembic_version'' | psql -U $POSTGRES_USER -d $POSTGRES_DB -tA').Trim()
if ($LASTEXITCODE -ne 0 -or -not $rev) { throw "cannot read the schema version; is the db container running?" }
if (-not $Out) { $Out = Join-Path $env:USERPROFILE "Downloads\garbagego-devdb-$(Get-Date -Format yyyy-MM-dd)-r$rev.dump" }

Invoke-Native 'pg_dump' { docker compose exec -T db sh -c 'pg_dump -U $POSTGRES_USER -d $POSTGRES_DB -Fc --data-only -t collection_stops -t collection_schedules -t stop_arrivals -f /tmp/devdb.dump' }
try {
    Invoke-Native 'copy out' { docker compose cp db:/tmp/devdb.dump $Out }
} finally {
    docker compose exec -T db rm -f /tmp/devdb.dump
}
$hash = (Get-FileHash $Out -Algorithm SHA256).Hash.ToLower()
Write-Host "exported: $Out"
Write-Host "schema revision: $rev"
Write-Host "sha256: $hash"
