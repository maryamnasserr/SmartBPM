"""Consolidated serialization/hash helpers must produce byte-identical output.

The expected strings and digests below were recorded from the three original copies of
canonical()/digest()/fingerprint() and the four original file-hash functions
(rag_knowledge, recommendation_evidence, simulation.common, day2, ml_training,
scripts/prepare_ml_dataset.py) on 2026-11-13, before consolidation into io_utils.
"""
import json

import pytest

from smartbpm import io_utils

REFERENCE = [
    ({'b': 1, 'a': [1.5, None, True, 'ü€'], 'z': {'y': 'x'}},
     '{"a":[1.5,null,true,"ü€"],"b":1,"z":{"y":"x"}}',
     'daf3c2d794ec90341170965939cf32c2791c38abe2c31fb71d57942f65d3c607'),
    ([], '[]', '4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945'),
    ('Declaration SUBMITTED by EMPLOYEE', '"Declaration SUBMITTED by EMPLOYEE"',
     '856efdcf7d5494adba0bd5f16eb66f9e5c2caebd483354b07f2048ef1fbd3353'),
    (0.1 + 0.2, '0.30000000000000004', '06bad31060c1212ae832de4c031f7b31e3b48aed57858294478cb19450cf34ca'),
    ({'k': -0.0, 'n': 10**20}, '{"k":-0.0,"n":100000000000000000000}',
     '3a17de02b791a9d07eacd6f8092b6e87fc468e5d7f744d438b425a87fb46ed16'),
]
FILE_BYTES = bytes(range(256)) * 1000 + 'SmartBPM ü'.encode()
FILE_SHA256 = 'fd014906d62f4e2033ece775baa0a1496633a1ee91fe840feb61accb1b5493e7'


@pytest.mark.parametrize('value,text,expected', REFERENCE)
def test_canonical_and_digest_match_pre_consolidation_reference(value, text, expected):
    assert io_utils.canonical(value) == text
    assert io_utils.digest(value) == expected


def test_file_hash_matches_pre_consolidation_reference(tmp_path):
    path = tmp_path / 'sample.bin'
    path.write_bytes(FILE_BYTES)
    assert io_utils.file_hash(path) == FILE_SHA256
    assert io_utils.file_hash(str(path)) == FILE_SHA256


def test_every_former_copy_is_now_the_single_implementation():
    from smartbpm import day2, ml_training, rag_knowledge, recommendation_evidence
    from smartbpm.simulation import common
    assert rag_knowledge.canonical is recommendation_evidence.canonical is common.canonical is io_utils.canonical
    assert rag_knowledge.digest is recommendation_evidence.fingerprint is common.digest is io_utils.digest
    assert day2.sha256 is ml_training.sha256 is recommendation_evidence.sha256 is common.file_hash is io_utils.file_hash


def test_canonical_rejects_nonfinite_numbers():
    with pytest.raises(ValueError):
        io_utils.canonical(float('nan'))


def test_reject_duplicate_keys_raises_the_given_error_and_keeps_order():
    class Marker(ValueError):
        pass
    hook = io_utils.reject_duplicate_keys(Marker('dup'))
    assert list(json.loads('{"b":1,"a":2}', object_pairs_hook=hook)) == ['b', 'a']
    with pytest.raises(Marker, match='dup'):
        json.loads('{"a":1,"a":2}', object_pairs_hook=hook)


def test_strict_parsers_still_reject_duplicate_keys():
    from smartbpm.rag_knowledge import KnowledgeError, strict_json
    from smartbpm.recommendation_validation import RecommendationError, parse_output
    with pytest.raises(KnowledgeError):
        strict_json('{"a":1,"a":2}')
    with pytest.raises(RecommendationError, match='strict finite JSON'):
        parse_output('{"a":1,"a":2}')


def test_portable_path_is_repo_relative_inside_root_and_absolute_outside(tmp_path):
    inside = tmp_path / 'data' / 'processed' / 'x.parquet'
    assert io_utils.portable_path(inside, tmp_path) == 'data/processed/x.parquet'
    outside = tmp_path.parent / 'elsewhere.txt'
    assert io_utils.portable_path(outside, tmp_path) == str(outside.resolve())
    assert io_utils.portable_path(inside) == str(inside.resolve())
