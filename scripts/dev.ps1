# Start the whole app for development on this laptop: each part in its own PowerShell window.
#   powershell -ExecutionPolicy Bypass -File scripts\dev.ps1
#
# Phone calls also use the edge on the office server (call controller + phone runtime). It runs in Docker there and
# restarts by itself: nothing to start for it here. Postgres and Redis run in Docker on this laptop.

$root = Split-Path -Parent $PSScriptRoot

function Start-Part($title, $dir, $command) {
    $script = "`$Host.UI.RawUI.WindowTitle = '$title'; Remove-Item Env:VIRTUAL_ENV -ErrorAction SilentlyContinue; Set-Location '$root\$dir'; $command"
    Start-Process powershell -ArgumentList '-NoExit', '-Command', $script
}

# The database first, then the API: it applies new database changes on start.
Push-Location "$root\backend\api"
uv run alembic upgrade head
Pop-Location

# 0.0.0.0: the office server reaches the API over the LAN to report phone calls.
Start-Part "VAP api :8001"      "backend\api"   "uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8001"
Start-Part "VAP jobs"           "backend\api"   "uv run python -m app.workers"
Start-Part "VAP voice runtime"  "backend\agent" "uv run python main.py"
Start-Part "VAP web :3000"      "frontend"      "npm run dev"

Write-Host "Started. Console: http://localhost:3000   API docs: http://localhost:8001/docs"
Write-Host "Do NOT run 'python -m app.telephony' here: the call controller runs on the office server."
