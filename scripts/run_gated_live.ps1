<#
.SYNOPSIS
    Gated live Groq evaluation (prompt v2.3, the FINAL run): SEL-A first, the rest only if SEL-A passes.

.DESCRIPTION
    Run from the repository root in Windows PowerShell 5.1 (or PowerShell 7):

        powershell -ExecutionPolicy Bypass -File scripts\run_gated_live.ps1            # live (asks for the key)
        powershell -ExecutionPolicy Bypass -File scripts\run_gated_live.ps1 -DryRun    # nothing sent, no key

    Step 1  SEL-A (both arms) if still remaining:  evaluate_rag.py --live --max-calls <n> --delay-seconds 70
    Step 2  Gate: if NEITHER SEL-A request is valid, stop; the other 8 are NOT sent.
    Step 3  Otherwise wait 70 s, then:              evaluate_rag.py --live --max-calls <n<=8> --delay-seconds 70
    Step 4  Always (finally, also on error or Ctrl+C): recreate outputs\eval\LIVE_RUNS_PAUSED and remove the key.

    evaluate_rag.py never sends a request twice (attempt ledger). This script has no loops and never re-sends.
    The key is read hidden, checked for the "gsk_" prefix, held only in $env:GROQ_API_KEY for the child process,
    and never written to a file, log or the console.
#>
[CmdletBinding()]
param(
    [switch]$DryRun,
    # Test hook only: the interpreter to use instead of .venv\Scripts\python.exe (tests/test_run_gated_live.py).
    [string]$PythonExe = '',
    # Test hook only: the pause between Step 1 and Step 3 (the --delay-seconds passed to evaluate_rag.py stays 70).
    [ValidateRange(0, 3600)][int]$GateWaitSeconds = 70
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

$Root = (Get-Location).Path
$Python = if ($PythonExe) { $PythonExe } else { Join-Path $Root '.venv\Scripts\python.exe' }
$Runner = 'scripts/evaluate_rag.py'
$PauseFile = Join-Path $Root 'outputs\eval\LIVE_RUNS_PAUSED'
$DelaySeconds = 70
$ExpectedPromptVersion = '2.3'  # the final, frozen prompt; refuse to run against any other version
$Prefix = if ($DryRun) { '[dry run] ' } else { '' }

function Write-Step([string]$Text) { Write-Host ''; Write-Host ($Prefix + $Text) -ForegroundColor Cyan }

function Get-EvalStatus {
    # Native stderr (library warnings) must not abort the script in PowerShell 5.1.
    $ErrorActionPreference = 'Continue'
    $lines = & $Python $Runner --status-json 2>$null
    $code = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    $json = @($lines | Where-Object { $_ -like '{*' }) | Select-Object -Last 1
    if ($code -ne 0 -or -not $json) { throw "evaluate_rag.py --status-json failed (exit $code)." }
    return ($json | ConvertFrom-Json)
}

function Invoke-Runner([string[]]$Arguments) {
    # Output goes straight to the console; only the exit code is returned.
    $ErrorActionPreference = 'Continue'
    & $Python $Runner @Arguments | Out-Host
    $code = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    return $code
}

function Get-Rows($Status, [string]$State, [switch]$SelA) {
    @($Status.requests | Where-Object {
        ($State -eq '' -or $_.state -eq $State) -and (-not $SelA -or $_.selection_id -like 'SEL-A-*')
    })
}

function Show-Status($Status, [int]$SentBefore) {
    Write-Host ''
    Write-Host ('{0,-30} {1,-10} {2,-10} {3}' -f 'selection', 'arm', 'state', 'attempt/role')
    foreach ($r in $Status.requests) {
        $attempt = if ($r.attempt_number) { "#$($r.attempt_number) $($r.role)" } else { '-' }
        Write-Host ('{0,-30} {1,-10} {2,-10} {3}' -f $r.selection_id, $r.arm, $r.state, $attempt)
    }
    $t = $Status.totals
    Write-Host ''
    Write-Host ("Prompt v{0}: sent this run {1} | sent in total {2} | valid {3} | invalid {4} | remaining {5}" -f `
        $Status.prompt_version, ($t.sent - $SentBefore), $t.sent, $t.valid, $t.invalid, $t.remaining)
}

function Invoke-Main {
    # a. Repository root and interpreter.
    if (-not (Test-Path (Join-Path $Root 'scripts\evaluate_rag.py')) -or -not (Test-Path (Join-Path $Root 'app.py'))) {
        Write-Host 'Run this from the SmartBPM repository root (the folder with app.py). Nothing was sent.' -ForegroundColor Red
        return 2
    }
    if (-not (Test-Path $Python)) {
        Write-Host "Missing $Python - create the virtual environment first. Nothing was sent." -ForegroundColor Red
        return 2
    }

    # b. Status; nothing to do when every request is answered.
    Write-Step 'Status before the run'
    $status = Get-EvalStatus
    $sentBefore = [int]$status.totals.sent
    Show-Status $status $sentBefore
    if ([string]$status.prompt_version -ne $ExpectedPromptVersion) {
        Write-Host ("The code targets prompt v{0}, but this script runs only the final v{1}. Nothing was sent." -f `
            $status.prompt_version, $ExpectedPromptVersion) -ForegroundColor Red
        return 2
    }
    if ([int]$status.totals.remaining -eq 0) {
        Write-Host ("All v{0} requests are already answered. Nothing to send." -f $status.prompt_version) -ForegroundColor Green
        return 0
    }

    # c. Key: hidden input, must start with gsk_, kept only in the child-process environment.
    if (-not $DryRun) {
        $secure = Read-Host 'Groq API key (input hidden)' -AsSecureString
        $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
        try {
            $env:GROQ_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
        } finally {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
            $secure.Dispose()
            Remove-Variable secure, bstr -ErrorAction SilentlyContinue
        }
        if (-not $env:GROQ_API_KEY -or -not $env:GROQ_API_KEY.StartsWith('gsk_')) {
            Write-Host 'That does not look like a Groq key (it must start with gsk_). Nothing was sent.' -ForegroundColor Red
            return 2
        }
    }

    # d. Remove the pause file.
    if ($DryRun) { Write-Step "would remove $PauseFile (left in place)" }
    elseif (Test-Path $PauseFile) { Remove-Item $PauseFile }

    # e. Step 1: SEL-A, both arms, only what is still remaining (cap = that count, so nothing else is sent).
    $selARemaining = @(Get-Rows $status 'remaining' -SelA).Count
    $sentStep1 = $false
    if ($selARemaining -gt 0) {
        Write-Step "Step 1: SEL-A ($selARemaining request(s)) --max-calls $selARemaining --delay-seconds $DelaySeconds"
        if ($DryRun) { $code = Invoke-Runner @('--dry-run') }
        else { $code = Invoke-Runner @('--live', '--max-calls', "$selARemaining", '--delay-seconds', "$DelaySeconds") }
        if ($code -ne 0) {
            Write-Host "evaluate_rag.py stopped with exit code $code (4 = Groq rate limit or authentication). No further calls." -ForegroundColor Red
            return $code
        }
        $sentStep1 = -not $DryRun
        $status = Get-EvalStatus
    } else {
        Write-Step 'Step 1: both SEL-A requests already answered; nothing to send.'
    }

    # f. Step 2: gate.
    $selAValid = @(Get-Rows $status 'valid' -SelA).Count
    Write-Step "Step 2: gate - SEL-A valid: $selAValid of $(@(Get-Rows $status '' -SelA).Count)"
    if ($selAValid -eq 0) {
        if ($DryRun) {
            Write-Host '[dry run] Nothing was sent, so SEL-A is not valid yet. In a live run the gate would stop here' `
                'unless at least one SEL-A request had passed; Step 3 below is shown for reference only.'
        } else {
            Write-Host 'Gate failed: no SEL-A request passed. The remaining 8 were NOT sent.' -ForegroundColor Yellow
            Show-Status $status $sentBefore
            return 1
        }
    }

    # g. Step 3: the rest, after a pause.
    $rest = @(Get-Rows $status 'remaining' | Where-Object { $_.selection_id -notlike 'SEL-A-*' }).Count
    $cap = [Math]::Min($rest, 8)
    if ($cap -gt 0) {
        if ($sentStep1) { Write-Step "waiting $GateWaitSeconds s before Step 3"; Start-Sleep -Seconds $GateWaitSeconds }
        Write-Step "Step 3: the remaining $cap request(s) --max-calls $cap --delay-seconds $DelaySeconds"
        if ($DryRun) { $code = Invoke-Runner @('--dry-run') }
        else { $code = Invoke-Runner @('--live', '--max-calls', "$cap", '--delay-seconds', "$DelaySeconds") }
        if ($code -ne 0) {
            Write-Host "evaluate_rag.py stopped with exit code $code (4 = Groq rate limit or authentication). No further calls." -ForegroundColor Red
            return $code
        }
        $status = Get-EvalStatus
    } else {
        Write-Step 'Step 3: nothing remaining outside SEL-A.'
    }

    # i. Final table.
    Write-Step 'Final status'
    Show-Status $status $sentBefore
    return 0
}

$exitCode = 2
try {
    $exitCode = Invoke-Main
} catch {
    Write-Host "Stopped: $($_.Exception.Message)" -ForegroundColor Red
    $exitCode = 2
} finally {
    # h. Step 4: always - drop the key first, then pause again (also on error or Ctrl+C).
    Remove-Item Env:GROQ_API_KEY -ErrorAction SilentlyContinue
    Remove-Variable secure, bstr -ErrorAction SilentlyContinue
    if ((Test-Path (Split-Path $PauseFile -Parent)) -and -not (Test-Path $PauseFile)) {
        try { Set-Content -Path $PauseFile -Value "Paused after the v$ExpectedPromptVersion run." -Encoding UTF8 }
        catch { Write-Host "Could not recreate $PauseFile - create it by hand." -ForegroundColor Red }
    }
    Write-Host ''
    Write-Host ("{0}Step 4: pause file present: {1}; GROQ_API_KEY in this session: {2}" -f $Prefix, `
        (Test-Path $PauseFile), [bool]$env:GROQ_API_KEY)
}
exit $exitCode
