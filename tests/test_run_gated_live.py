"""scripts/run_gated_live.ps1 end to end against a STUB evaluate_rag.py in a temporary fake repo (no network, no key).

The stub simulates outcomes per request and logs each invocation's arguments, whether a key was present and whether
the pause file existed; it never logs the key itself.
"""
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/run_gated_live.ps1'
POWERSHELL = shutil.which('powershell') or shutil.which('powershell.exe')
pytestmark = [pytest.mark.integration,
              pytest.mark.skipif(sys.platform != 'win32' or not POWERSHELL, reason='Windows PowerShell 5.1 required')]
TEST_KEY = 'gsk_TESTONLYnotarealkey0123456789'
SELECTIONS = ['SEL-A-payment-end', 'SEL-B-supervisor-to-payment', 'SEL-C-rejection-resubmission',
              'SEL-D-budget-owner-path', 'SEL-E-long-running-ml-xai']  # as in outputs/eval/evidence_selections.json
PAIRS = [(s, arm) for s in SELECTIONS for arm in ('groq_only', 'groq_rag')]
A = 'SEL-A-payment-end'

STUB = r'''
import json, os, sys
from pathlib import Path
root = Path.cwd()
state = json.loads((root / 'state.json').read_text())
args = sys.argv[1:]
key = os.environ.get('GROQ_API_KEY', '')
paused = (root / 'outputs/eval/LIVE_RUNS_PAUSED').exists()
with (root / 'calls.jsonl').open('a') as log:
    log.write(json.dumps({'args': args, 'key_set': bool(key), 'key_prefix_ok': key.startswith('gsk_'), 'paused': paused}) + '\n')
rows = state['requests']
if '--status-json' in args:
    count = lambda s: sum(r['state'] == s for r in rows)
    print(json.dumps({'prompt_version': state.get('prompt_version', '2.3'), 'requests': rows, 'totals': {
        'requests': len(rows), 'valid': count('valid'), 'invalid': count('invalid'), 'remaining': count('remaining'),
        'sent': state['sent']}}))
    sys.exit(0)
if '--dry-run' in args:
    print('Dry run only: nothing was sent.')
    sys.exit(0)
if '--live' in args:
    if paused:
        print('Refusing: live runs are paused. Nothing was sent.')
        sys.exit(3)
    n = int(args[args.index('--max-calls') + 1])
    for r in rows:
        if n == 0:
            break
        if r['state'] != 'remaining':
            continue
        outcome = state['outcomes'].get(r['selection_id'] + '/' + r['arm'], 'valid')
        state['sent'] += 1
        n -= 1
        if outcome == 'stop':
            (root / 'state.json').write_text(json.dumps(state))
            print('Stopped: Groq refused the run (rate limit or authentication). No further calls were made.')
            sys.exit(4)
        r.update(state=outcome, attempt_number=1, role='primary')
    (root / 'state.json').write_text(json.dumps(state))
    sys.exit(0)
sys.exit(9)
'''


def fake_repo(tmp_path, outcomes=None, done=None):
    (tmp_path / 'scripts').mkdir()
    (tmp_path / 'scripts/evaluate_rag.py').write_text(STUB, encoding='utf-8')
    (tmp_path / 'app.py').write_text('', encoding='utf-8')
    (tmp_path / 'outputs/eval').mkdir(parents=True)
    (tmp_path / 'outputs/eval/LIVE_RUNS_PAUSED').write_text('paused', encoding='utf-8')
    done = done or {}
    rows = [{'selection_id': s, 'arm': a, 'state': done.get(f'{s}/{a}', 'remaining'),
             'attempt_number': 1 if f'{s}/{a}' in done else None, 'role': 'primary' if f'{s}/{a}' in done else None,
             'retries': [], 'no_response_attempts': 0, 'request_buildable': True} for s, a in PAIRS]
    state = {'requests': rows, 'outcomes': outcomes or {}, 'sent': len(done)}
    (tmp_path / 'state.json').write_text(json.dumps(state), encoding='utf-8')
    return tmp_path


def run(repo, key=None, dry=False):
    """Run the UNCHANGED script. Read-Host is replaced by a session function (functions win over cmdlets), which
    returns the fake key as a SecureString, or fails loudly when no key prompt is expected."""
    if key is None:
        fake = "function Read-Host { throw 'TEST: unexpected key prompt' }"
    else:
        fake = f"function Read-Host {{ param([string]$Prompt, [switch]$AsSecureString) " \
               f"ConvertTo-SecureString '{key}' -AsPlainText -Force }}"
    call = (f"{fake}; & '{SCRIPT}' -PythonExe '{sys.executable}' -GateWaitSeconds 0" + (' -DryRun' if dry else '')
            + '; exit $LASTEXITCODE')
    argv = [POWERSHELL, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command', call]
    env = {k: v for k, v in __import__('os').environ.items() if k != 'GROQ_API_KEY'}
    result = subprocess.run(argv, cwd=repo, capture_output=True, text=True, env=env, timeout=180, stdin=subprocess.DEVNULL)
    calls = [json.loads(l) for l in (repo / 'calls.jsonl').read_text().splitlines()] if (repo / 'calls.jsonl').exists() else []
    live = [c for c in calls if '--live' in c['args']]
    return result, calls, live


def assert_clean_end(repo, result):
    output = result.stdout + result.stderr
    assert TEST_KEY not in output and 'TESTONLY' not in output  # the key is never echoed
    for path in repo.rglob('*'):
        if path.is_file():
            assert 'TESTONLY' not in path.read_text(encoding='utf-8', errors='replace'), path
    assert (repo / 'outputs/eval/LIVE_RUNS_PAUSED').exists()
    assert 'GROQ_API_KEY in this session: False' in output


def test_gate_passes_runs_sel_a_then_the_remaining_eight(tmp_path):
    repo = fake_repo(tmp_path, outcomes={f'{A}/groq_only': 'invalid', f'{A}/groq_rag': 'valid'})
    result, calls, live = run(repo, TEST_KEY)
    assert result.returncode == 0, result.stdout + result.stderr
    assert [c['args'] for c in live] == [['--live', '--max-calls', '2', '--delay-seconds', '70'],
                                         ['--live', '--max-calls', '8', '--delay-seconds', '70']]
    assert all(c['key_set'] and c['key_prefix_ok'] and not c['paused'] for c in live)
    assert not any(c['key_set'] for c in calls if '--status-json' in c['args'] and calls.index(c) == 0)
    assert 'sent this run 10 | sent in total 10 | valid 9 | invalid 1 | remaining 0' in result.stdout
    assert_clean_end(repo, result)


def test_gate_fails_when_neither_sel_a_request_is_valid(tmp_path):
    repo = fake_repo(tmp_path, outcomes={f'{A}/groq_only': 'invalid', f'{A}/groq_rag': 'invalid'})
    result, calls, live = run(repo, TEST_KEY)
    assert result.returncode == 1
    assert [c['args'] for c in live] == [['--live', '--max-calls', '2', '--delay-seconds', '70']]
    assert 'Gate failed: no SEL-A request passed. The remaining 8 were NOT sent.' in result.stdout
    assert 'remaining 8' in result.stdout
    assert_clean_end(repo, result)


def test_key_without_gsk_prefix_sends_nothing(tmp_path):
    repo = fake_repo(tmp_path)
    result, calls, live = run(repo, 'not-a-groq-key-TESTONLY')
    assert result.returncode == 2 and live == []
    assert 'must start with gsk_' in result.stdout and 'Nothing was sent' in result.stdout
    assert_clean_end(repo, result)


def test_provider_stop_exits_and_cleans_up_without_further_calls(tmp_path):
    repo = fake_repo(tmp_path, outcomes={f'{A}/groq_rag': 'stop'})
    result, calls, live = run(repo, TEST_KEY)
    assert result.returncode == 4 and len(live) == 1
    assert 'stopped with exit code 4' in result.stdout
    assert_clean_end(repo, result)


def test_all_answered_exits_without_asking_for_a_key(tmp_path):
    repo = fake_repo(tmp_path, done={f'{s}/{a}': 'valid' for s, a in PAIRS})
    result, calls, live = run(repo, key=None)
    assert result.returncode == 0 and live == []
    assert 'All v2.3 requests are already answered. Nothing to send.' in result.stdout
    assert 'Groq API key' not in result.stdout + result.stderr
    assert_clean_end(repo, result)


def test_refuses_when_the_code_targets_another_prompt_version(tmp_path):
    repo = fake_repo(tmp_path)
    state = json.loads((repo / 'state.json').read_text(encoding='utf-8'))
    state['prompt_version'] = '2.2'
    (repo / 'state.json').write_text(json.dumps(state), encoding='utf-8')
    result, calls, live = run(repo, key=None)  # refused before the key prompt
    assert result.returncode == 2 and live == []
    assert 'runs only the final v2.3. Nothing was sent.' in result.stdout
    assert_clean_end(repo, result)


def test_step_1_is_capped_to_the_sel_a_requests_still_remaining(tmp_path):
    repo = fake_repo(tmp_path, done={f'{A}/groq_only': 'valid'})
    result, calls, live = run(repo, TEST_KEY)
    assert result.returncode == 0
    assert [c['args'] for c in live] == [['--live', '--max-calls', '1', '--delay-seconds', '70'],
                                         ['--live', '--max-calls', '8', '--delay-seconds', '70']]
    assert_clean_end(repo, result)


def test_dry_run_sends_nothing_asks_no_key_and_keeps_the_pause_file(tmp_path):
    repo = fake_repo(tmp_path)
    result, calls, live = run(repo, key=None, dry=True)
    assert result.returncode == 0 and live == []
    assert sum('--dry-run' in c['args'] for c in calls) == 2 and not any(c['key_set'] for c in calls)
    assert all(c['paused'] for c in calls)  # the pause file is never removed in a dry run
    assert '[dry run] would remove' in result.stdout and 'Groq API key' not in result.stdout
    assert_clean_end(repo, result)


def test_script_is_ascii_and_never_echoes_or_stores_the_key():
    text = SCRIPT.read_text(encoding='utf-8')
    assert text.isascii()  # Windows PowerShell 5.1 reads BOM-less scripts as ANSI
    assert 'SecureStringToBSTR' in text and 'PtrToStringBSTR' in text and 'ZeroFreeBSTR' in text
    assert "StartsWith('gsk_')" in text and '} finally {' in text
    for forbidden in ('Write-Host $env:GROQ_API_KEY', 'Out-File', 'Add-Content', 'Export-Clixml', 'Start-Transcript',
                      'ConvertFrom-SecureString', 'while (', 'for (', 'do {'):
        assert forbidden not in text, forbidden
