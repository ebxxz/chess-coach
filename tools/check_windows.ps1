# Starts start.bat in a folder and tries the app: page, opponent, engine, and that a second copy is refused.
param([string]$Folder, [string]$Python)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $Folder
$app = Start-Process cmd -ArgumentList '/c start.bat --no-browser > out.txt 2>&1' -PassThru -WindowStyle Hidden
$url = 'http://127.0.0.1:8137'
$ok = $false
foreach ($i in 1..120) {
  try { Invoke-WebRequest "$url/" -TimeoutSec 5 | Out-Null; $ok = $true; break } catch { Start-Sleep 2 }
  if ($app.HasExited) { break }
}
Get-Content out.txt
if (-not $ok) { throw 'The app did not start' }
$json = @{ ContentType = 'application/json'; Method = 'Post' }
$reply = Invoke-RestMethod "$url/api/reply" @json -Body '{"moves":["a2a4","h7h5","a4a5","h5h4"],"level":400}'
$best = Invoke-RestMethod "$url/api/best" @json -Body '{"fen":"rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"}'
"opponent: $($reply.move.san) ($($reply.source)), best first move: $($best.move.san)"
if (-not $best.move.san -or $reply.source -ne 'model') { throw 'Wrong answer' }
if (-not (Test-Path 'data\coach.db')) { throw 'No database' }
$ErrorActionPreference = 'Continue'
& $Python -m coach --no-browser
if ($LASTEXITCODE -eq 0) { throw 'A second copy could use the same port' }
taskkill /T /F /PID $app.Id | Out-Null
exit 0
