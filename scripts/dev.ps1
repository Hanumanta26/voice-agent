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

Start-Part "VAP api :8001"      "backend\api"   "uv run uvicorn app.main:app --reload --port 8001"
Start-Part "VAP jobs"           "backend\api"   "uv run python -m app.workers"
Start-Part "VAP voice runtime"  "backend\agent" "uv run python main.py"
Start-Part "VAP web :3000"      "frontend"      "npm run dev"

# The tunnel to the office server, both ways: phone calls there reach this laptop's API through it (server side:
# 127.0.0.1:18001), and the API here reaches the phone switch (laptop side: 127.0.0.1:18088, so ARI_URL in .env is
# http://127.0.0.1:18088/ari). The key ~/.ssh/vap_edge may only open these two. Reconnects by itself if it drops.
$tunnel = "while (`$true) { ssh -i `"`$HOME\.ssh\vap_edge`" -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 " +
          "-o ServerAliveCountMax=3 -o StrictHostKeyChecking=accept-new -R 127.0.0.1:18001:127.0.0.1:8001 -L 127.0.0.1:18088:192.168.1.9:8088 wow@192.168.1.9;" +
          "Write-Host 'Tunnel closed, reconnecting in 5 s...'; Start-Sleep 5 }"
Start-Part "VAP tunnel to office server" "." $tunnel

Write-Host "Started. Console: http://localhost:3000   API docs: http://localhost:8001/docs"
Write-Host "Keep the 'VAP tunnel' window open: phone calls need it."
Write-Host "Do NOT run 'python -m app.telephony' here: the call controller runs on the office server."
