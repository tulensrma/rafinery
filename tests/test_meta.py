"""Tests for exiftool helpers, with the exiftool subprocess faked."""

import subprocess

import pytest

from rafinery import meta


def _fake_run(returncode, stderr=""):
    def fake(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, returncode, stdout="", stderr=stderr)

    return fake


def test_copy_metadata_raises_on_exiftool_failure(monkeypatch):
    monkeypatch.setattr(meta, "HAVE_EXIFTOOL", True)
    monkeypatch.setattr(
        meta.subprocess, "run", _fake_run(1, "Error: bad tag structure\n")
    )
    with pytest.raises(RuntimeError, match="bad tag structure"):
        meta.copy_metadata("a.RAF", "a.jpg")


def test_copy_metadata_silent_on_success(monkeypatch):
    monkeypatch.setattr(meta, "HAVE_EXIFTOOL", True)
    monkeypatch.setattr(meta.subprocess, "run", _fake_run(0))
    meta.copy_metadata("a.RAF", "a.jpg")  # no exception


def test_copy_metadata_noop_without_exiftool(monkeypatch):
    monkeypatch.setattr(meta, "HAVE_EXIFTOOL", False)

    def explode(*a, **kw):
        raise AssertionError("subprocess should not run")

    monkeypatch.setattr(meta.subprocess, "run", explode)
    meta.copy_metadata("a.RAF", "a.jpg")
