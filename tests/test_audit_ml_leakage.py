"""The ML audit guard must refuse any read of ML files that could return locked test rows."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('audit_ml_leakage', ROOT / 'scripts/audit_ml_leakage.py')
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


@pytest.fixture
def guarded():
    calls = []
    return audit.guard_test_rows(lambda path, *a, **k: calls.append((Path(str(path)).name, k.get('filters'))) or 'rows'), calls


@pytest.mark.parametrize('filters', [None, [], [('split', '==', 'test')], [('split', 'in', ['train', 'test'])],
                                     [('eligibility', '==', 'unresolved_eligible')]])
def test_guard_refuses_reads_that_could_include_test_rows(guarded, filters):
    read, calls = guarded
    for name in audit.ML_FILES:
        with pytest.raises(PermissionError):
            read(ROOT / 'data/processed' / name, filters=filters)
    assert calls == []


@pytest.mark.parametrize('filters', [[('split', '==', 'train')], [('split', '==', 'validation')],
                                     [('split', 'in', ['train', 'validation'])]])
def test_guard_allows_train_and_validation_reads(guarded, filters):
    read, calls = guarded
    assert read(ROOT / 'data/processed/domestic_declarations_ml_ready.parquet', filters=filters) == 'rows'
    assert read(ROOT / 'data/processed/domestic_declarations_cleaned.parquet') == 'rows'  # not an ML partition file
