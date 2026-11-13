"""Shared pytest configuration.

Tests marked ``locked`` read rows of the reserved final ML test partition. They are
skipped by default so a plain ``pytest`` run never touches the locked test set; they
run only when explicitly selected, e.g. ``pytest -m locked``.
"""
import pytest


def pytest_collection_modifyitems(config, items):
    if 'locked' in (config.getoption('markexpr') or ''):
        return
    skip = pytest.mark.skip(reason='locked final-test data; run explicitly with -m locked')
    for item in items:
        if item.get_closest_marker('locked'):
            item.add_marker(skip)
