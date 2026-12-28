"""The freeze must notice every change to a frozen file."""
import json

import pytest

from core import freeze


@pytest.fixture
def frozen(tmp_path, monkeypatch):
    monkeypatch.setattr(freeze, "ROOT", tmp_path)
    monkeypatch.setattr(freeze, "FROZEN", ["prompt.py", "policy.yaml"])
    for name in freeze.FROZEN:
        (tmp_path / name).write_text("original")
    hashes = {name: freeze.file_hash(name) for name in freeze.FROZEN}
    (tmp_path / "eval").mkdir()
    (tmp_path / freeze.RECORD).write_text(json.dumps({"sha256": hashes}))
    return tmp_path


def test_unchanged_files_pass(frozen):
    assert freeze.changed_files() == []


def test_one_changed_character_is_found(frozen):
    (frozen / "prompt.py").write_text("original ")
    assert freeze.changed_files() == ["prompt.py"]


def test_a_file_missing_from_the_record_is_found(frozen):
    (frozen / freeze.RECORD).write_text(json.dumps({"sha256": {}}))
    assert freeze.changed_files() == ["prompt.py", "policy.yaml"]


def test_missing_record_is_not_a_pass(frozen):
    (frozen / freeze.RECORD).unlink()
    assert freeze.changed_files() == ["eval/freeze.json (missing)"]


def test_a_freeze_cannot_be_overwritten(frozen):
    with pytest.raises(SystemExit):
        freeze.write_record()
