param([ValidateRange(1024,65525)][int]$Port = 8501)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
$appPath = Join-Path $projectRoot 'app.py'
if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Project Python is missing: .venv\Scripts\python.exe' }
$runtimePath = Join-Path $projectRoot 'outputs\reports\baseline_phase\runtime'
New-Item -ItemType Directory -Path $runtimePath -Force | Out-Null
$selectedPort = $null
foreach ($candidatePort in $Port..($Port + 9)) {
    # A listener on IPv6 can serve localhost while an IPv4-only bind succeeds.
    $existingListeners = @(Get-NetTCPConnection -State Listen -LocalPort $candidatePort -ErrorAction SilentlyContinue)
    if ($existingListeners.Count -gt 0) { continue }
    $probe = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $candidatePort)
    try { $probe.Start(); $selectedPort = $candidatePort; break }
    catch [System.Net.Sockets.SocketException] { }
    finally { $probe.Stop() }
}
if ($null -eq $selectedPort) { throw 'No available local port in the requested range.' }
$arguments = @('-m', 'streamlit', 'run', ('"' + $appPath + '"'), '--server.headless', 'true', '--server.address', '127.0.0.1', '--server.port', $selectedPort)
$serverProcess = Start-Process -FilePath $pythonPath -ArgumentList $arguments -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtimePath 'streamlit.stdout.log') -RedirectStandardError (Join-Path $runtimePath 'streamlit.stderr.log')
$url = 'http://localhost:' + $selectedPort
$ready = $false
for ($attempt = 0; $attempt -lt 40; $attempt++) {
    $serverProcess.Refresh()
    if ($serverProcess.HasExited) { throw ('Streamlit exited. Inspect logs in ' + $runtimePath) }
    try {
        $response = Invoke-WebRequest -Uri ('http://127.0.0.1:' + $selectedPort + '/_stcore/health') -UseBasicParsing -TimeoutSec 2
        if ($response.StatusCode -eq 200 -and $response.Content.Trim() -eq 'ok') { $ready = $true; break }
    } catch { }
    Start-Sleep -Milliseconds 500
}
if (-not $ready) { throw ('Server did not become healthy. Inspect logs in ' + $runtimePath) }
$launch = [ordered]@{ url = $url; port = $selectedPort; process_id = $serverProcess.Id; health_status = 200; python = $pythonPath; app = $appPath; command = ($pythonPath + ' -m streamlit run "' + $appPath + '" --server.address 127.0.0.1 --server.port ' + $selectedPort) }
$launch | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $runtimePath 'launch.json') -Encoding UTF8
Write-Output ('SmartBPM is running at ' + $url + ' (PID ' + $serverProcess.Id + ')')
