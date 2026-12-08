"""Load the project's .env into the process environment at application start (python-dotenv).

Call `load_env()` once from an entry point (app.py, CLI scripts), never from library code. Variables already set in
the environment win over .env. Values are never logged, printed or returned. Tests set SMARTBPM_NO_DOTENV=1 so a
developer's real .env is never read during pytest.
"""
import logging
import os
from pathlib import Path

LOG = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DISABLE_ENV = 'SMARTBPM_NO_DOTENV'


def load_env(path=None):
    """True when a .env file was found and loaded; False when skipped, absent or python-dotenv is missing."""
    if os.environ.get(DISABLE_ENV) == '1':
        return False
    path = Path(path) if path is not None else PROJECT_ROOT / '.env'
    if not path.is_file():
        return False
    try:
        from dotenv import load_dotenv
    except ImportError:
        LOG.warning('python-dotenv is not installed, so .env was not loaded. Run: pip install -r requirements.txt')
        return False
    return bool(load_dotenv(path, override=False))
