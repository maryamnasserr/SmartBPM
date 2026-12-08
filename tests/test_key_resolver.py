"""Groq key resolution: environment -> user secrets file -> project secrets file. FAKE files only, never real ones.

The display/status never contains the key; a stored key never makes evaluation calls by itself; no secrets or .env
file is tracked by git.
"""
import importlib.util
import logging
from pathlib import Path
import subprocess

import pytest

import smartbpm.recommendation_llm as llm


@pytest.fixture(autouse=True)
def _groq_provider(monkeypatch):
    """This module covers the Groq path, kept selectable to reproduce earlier results (default provider is OpenAI)."""
    monkeypatch.setenv('SMARTBPM_LLM_PROVIDER', 'groq')


ROOT = Path(__file__).resolve().parents[1]
FAKE_USER = 'gsk_FAKEUSERKEY_TEST_ONLY_0000000000'
FAKE_PROJECT = 'gsk_FAKEPROJECTKEY_TEST_ONLY_00000000'
FAKE_ENV = 'gsk_FAKEENVKEY_TEST_ONLY_000000000000'


@pytest.fixture
def files(tmp_path, monkeypatch):
    user, project = tmp_path / 'user' / 'secrets.toml', tmp_path / 'project' / 'secrets.toml'
    user.parent.mkdir()
    project.parent.mkdir()
    monkeypatch.setattr(llm, 'secret_files', lambda: ((user, 'user secrets file'), (project, 'project secrets file')))
    return user, project


def test_real_secret_files_are_hidden_from_every_test():
    assert llm.secret_files() == ()  # conftest: no test can ever load the owner's real key


def test_default_locations_are_user_then_project(monkeypatch, tmp_path):
    monkeypatch.undo()  # the real function (it only builds paths; nothing is read here)
    monkeypatch.setenv('USERPROFILE', str(tmp_path / 'home'))
    (user, user_label), (project, project_label) = llm.secret_files()
    assert user == tmp_path / 'home' / '.streamlit' / 'secrets.toml' and user_label == 'user secrets file'
    assert project == ROOT / '.streamlit' / 'secrets.toml' and project_label == 'project secrets file'


def test_order_environment_then_user_then_project(files, monkeypatch):
    user, project = files
    assert llm.resolve_api_key() == ('', 'not found') and llm.key_status() == 'Groq key: not found'
    project.write_text(f'GROQ_API_KEY = "{FAKE_PROJECT}"\n', encoding='utf-8')
    assert llm.resolve_api_key() == (FAKE_PROJECT, 'project secrets file')
    user.write_text(f'GROQ_API_KEY = "{FAKE_USER}"\n', encoding='utf-8')
    assert llm.resolve_api_key() == (FAKE_USER, 'user secrets file')
    assert llm.key_status() == 'Groq key: loaded from user secrets file'
    monkeypatch.setenv('GROQ_API_KEY', FAKE_ENV)
    assert llm.resolve_api_key() == (FAKE_ENV, 'environment') and llm.key_status() == 'Groq key: loaded from environment'
    config = llm.load_config()
    assert config.provider == 'groq' and config.api_key == FAKE_ENV and config.retries == 0
    assert FAKE_ENV not in repr(config)


@pytest.mark.parametrize('content', ['', 'GROQ_API_KEY = ""\n', 'GROQ_API_KEY = "   "\n', 'OTHER = "x"\n',
                                     'GROQ_API_KEY = 123\n', '[groq]\nGROQ_API_KEY = "nested-is-ignored"\n'])
def test_empty_or_unusable_values_fall_through(files, content):
    user, project = files
    user.write_text(content, encoding='utf-8')
    project.write_text(f'GROQ_API_KEY = "{FAKE_PROJECT}"\n', encoding='utf-8')
    assert llm.resolve_api_key() == (FAKE_PROJECT, 'project secrets file')


def test_file_written_with_a_byte_order_mark_is_read(files):
    """Windows PowerShell 5.1 Set-Content/Out-File -Encoding UTF8 writes a BOM; the key must still be found."""
    user, _ = files
    user.write_bytes(b'\xef\xbb\xbf' + f'GROQ_API_KEY = "{FAKE_USER}"\r\n'.encode('utf-8'))
    assert llm.resolve_api_key() == (FAKE_USER, 'user secrets file')


def test_broken_file_is_ignored_without_logging_its_content(files, caplog):
    user, project = files
    user.write_text(f'GROQ_API_KEY = "{FAKE_USER}\nthis is not toml', encoding='utf-8')
    with caplog.at_level(logging.WARNING):
        assert llm.resolve_api_key() == ('', 'not found')
    assert 'user secrets file could not be read' in caplog.text
    assert FAKE_USER not in caplog.text and 'gsk_' not in caplog.text


def test_status_line_never_contains_the_key(files):
    user, _ = files
    user.write_text(f'GROQ_API_KEY = "{FAKE_USER}"\n', encoding='utf-8')
    status = llm.key_status()
    assert FAKE_USER not in status and 'gsk' not in status and 'FAKE' not in status


def test_stored_key_never_makes_evaluation_calls_by_itself(files, tmp_path, monkeypatch):
    """A key in a secrets file is found, but evaluate_rag.py still needs --live, a call cap and NO pause file."""
    user, _ = files
    user.write_text(f'GROQ_API_KEY = "{FAKE_USER}"\n', encoding='utf-8')
    spec = importlib.util.spec_from_file_location('evaluate_rag_keys', ROOT / 'scripts/evaluate_rag.py')
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    resolved = []
    original = llm.resolve_api_key
    monkeypatch.setattr(llm, 'resolve_api_key', lambda: resolved.append(1) or original())

    class Adapter:
        calls = 0

        def complete(self, **kwargs):
            Adapter.calls += 1
            pytest.fail('No evaluation call may be sent')
    out_root = tmp_path / 'eval'
    out_root.mkdir()
    (out_root / runner.PAUSE_FILE).write_text('paused', encoding='utf-8')
    for argv, code in ((['--live', '--max-calls', '1'], 3),       # paused: refused before the key is looked up
                       (['--max-calls', '1'], 2),                 # no --live: refused
                       (['--live'], 3)):                          # paused wins before the missing cap
        lines = []
        assert runner.main(argv + ['--out-root', str(out_root), '--db', str(tmp_path / 'e.sqlite3')],
                           inputs=('unused', 'unused', 'unused'), adapter=Adapter(), out=lines.append) == code
        assert 'Nothing was sent' in lines[0]
    assert resolved == [] and Adapter.calls == 0
    (out_root / runner.PAUSE_FILE).unlink()
    lines = []
    assert runner.main(['--live', '--out-root', str(out_root)], inputs=('u', 'u', 'u'), adapter=Adapter(),
                       out=lines.append) == 2  # unpaused but no cap: still refused
    assert Adapter.calls == 0 and 'needs --max-calls' in lines[0]


def test_no_secrets_or_env_file_is_tracked_by_git():
    tracked = subprocess.run(['git', 'ls-files'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    leaked = [f for f in tracked if Path(f).name == 'secrets.toml' or Path(f).name.startswith('secrets.')
              and Path(f).suffix == '.toml' and 'example' not in f and 'sample' not in f
              or Path(f).name == '.env' or (Path(f).name.startswith('.env.') and not Path(f).name.endswith(
                  ('.example', '.sample', '.template')))]
    assert leaked == []
    ignored = subprocess.run(['git', 'check-ignore', '.streamlit/secrets.toml', '.env'], cwd=ROOT,
                             capture_output=True, text=True).stdout.split()
    assert ignored == ['.streamlit/secrets.toml', '.env']
