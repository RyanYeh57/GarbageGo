# Load the shared dev database (from export-devdb.ps1) into this computer's db container.
# Replaces collection stops, schedules and stop_arrivals; raw GPS is kept.
#
# Usage, from the repo root, after `docker compose up -d --build` and /health says "db":"ok":
#   powershell -ExecutionPolicy Bypass -File scripts\db\restore-devdb.ps1 <dump file>
param([Parameter(Mandatory = $true)][string]$Dump)
$ErrorActionPreference = 'Stop'

function Invoke-Native([string]$What, [scriptblock]$Cmd) {
    & $Cmd
    if ($LASTEXITCODE -ne 0) { throw "$What failed (exit $LASTEXITCODE)" }
}

if (-not (Test-Path $Dump)) { throw "file not found: $Dump" }
$Dump = (Resolve-Path $Dump).Path

# The worker rewrites today's stop_arrivals every 5 minutes; keep it out of the way.
Invoke-Native 'stop worker' { docker compose stop worker }
try {
    Invoke-Native 'copy in' { docker compose cp $Dump db:/tmp/devdb.dump }
    # Empty the three tables, then load in one transaction; any error stops the load.
    Invoke-Native 'restore' { docker compose exec -T db sh -c 'echo ''TRUNCATE collection_stops, collection_schedules, stop_arrivals CASCADE'' | psql -U $POSTGRES_USER -d $POSTGRES_DB -v ON_ERROR_STOP=1 -q && pg_restore -U $POSTGRES_USER -d $POSTGRES_DB --data-only --single-transaction --exit-on-error /tmp/devdb.dump; rc=$?; rm -f /tmp/devdb.dump; exit $rc' }
} finally {
    docker compose start worker
}
docker compose exec -T db sh -c 'echo ''select (select count(*) from collection_stops) as stops, (select count(*) from collection_schedules) as schedules, (select count(*) from stop_arrivals) as arrivals'' | psql -U $POSTGRES_USER -d $POSTGRES_DB'
Write-Host "restore done"
