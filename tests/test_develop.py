"""Tests for the develop batch orchestrator, with darktable stubbed out.

dt.render is replaced by a fake that writes a small PNG, so these run
without darktable or exiftool installed.
"""

import glob
import os

import pytest
from PIL import Image

from rafinery import develop as develop_mod
from rafinery import dt, meta


def _fake_render(dtbin, raw, base, config_dir):
    Image.new("RGB", (32, 24), (120, 90, 60)).save(base)


def _setup(tmp_path, monkeypatch, n_raws=2):
    src = tmp_path / "raws"
    out = tmp_path / "out"
    src.mkdir()
    for i in range(n_raws):
        (src / f"IMG{i}.RAF").write_bytes(b"raw")
    monkeypatch.setattr(dt, "resolve_darktable", lambda p=None: "darktable-cli")
    monkeypatch.setattr(dt, "render", _fake_render)
    return str(src), str(out)


def test_develop_renders_and_leaves_no_temp_files(tmp_path, monkeypatch):
    src, out = _setup(tmp_path, monkeypatch)
    stats = develop_mod.develop(src, out, denoise=False)
    assert stats == {"rendered": 2, "skipped": 0, "failed": 0, "total": 2}
    assert sorted(os.listdir(out)) == ["IMG0.jpg", "IMG1.jpg"]
    assert not glob.glob(os.path.join(out, "*.part.jpg"))


def test_output_names_rejects_cross_group_collisions():
    # A.RAF/A.DNG disambiguate to A.raf.jpg/A.dng.jpg — but A.raf.NEF is a
    # different stem group whose name A.raf.jpg collides with the first
    with pytest.raises(ValueError, match="collision.*A.raf.jpg"):
        develop_mod.output_names(["/x/A.RAF", "/x/A.DNG", "/x/A.raf.NEF"])


def test_collision_aborts_before_any_rendering(tmp_path, monkeypatch):
    src = tmp_path / "raws"
    out = tmp_path / "out"
    src.mkdir()
    for name in ("A.RAF", "A.DNG", "A.raf.NEF"):
        (src / name).write_bytes(b"raw")
    monkeypatch.setattr(dt, "resolve_darktable", lambda p=None: "darktable-cli")

    def must_not_render(*args, **kwargs):
        raise AssertionError("render must not be reached on a collision")

    monkeypatch.setattr(dt, "render", must_not_render)
    with pytest.raises(ValueError, match="collision"):
        develop_mod.develop(str(src), str(out), denoise=False)
    assert not out.exists() or os.listdir(out) == []


def test_temp_name_cannot_clobber_another_raws_output(tmp_path, monkeypatch):
    # a.part.dng's FINAL output is a.part.jpg; with a deterministic
    # <stem>.part.jpg temp scheme, a.rw2's TEMP path would be that same
    # file and its promotion would destroy a.part.dng's render
    src = tmp_path / "raws"
    out = tmp_path / "out"
    src.mkdir()
    (src / "a.part.dng").write_bytes(b"raw")
    (src / "a.rw2").write_bytes(b"raw")
    monkeypatch.setattr(dt, "resolve_darktable", lambda p=None: "darktable-cli")
    monkeypatch.setattr(dt, "render", _fake_render)
    stats = develop_mod.develop(str(src), str(out), denoise=False)
    assert stats["rendered"] == 2 and stats["failed"] == 0
    assert sorted(os.listdir(out)) == ["a.jpg", "a.part.jpg"]


def test_duplicate_stems_get_distinct_outputs(tmp_path, monkeypatch):
    src = tmp_path / "raws"
    out = tmp_path / "out"
    src.mkdir()
    (src / "IMG001.RAF").write_bytes(b"raw")
    (src / "IMG001.DNG").write_bytes(b"raw")
    monkeypatch.setattr(dt, "resolve_darktable", lambda p=None: "darktable-cli")
    monkeypatch.setattr(dt, "render", _fake_render)
    stats = develop_mod.develop(str(src), str(out), denoise=False)
    assert stats["rendered"] == 2 and stats["skipped"] == 0
    assert sorted(os.listdir(out)) == ["IMG001.dng.jpg", "IMG001.raf.jpg"]


def test_develop_skips_existing_outputs(tmp_path, monkeypatch):
    src, out = _setup(tmp_path, monkeypatch)
    os.makedirs(out)
    Image.new("RGB", (8, 8)).save(os.path.join(out, "IMG0.jpg"))
    stats = develop_mod.develop(src, out, denoise=False)
    assert stats["skipped"] == 1 and stats["rendered"] == 1


def test_temp_creation_failure_is_a_per_file_failure(tmp_path, monkeypatch):
    # disk-full (etc.) while reserving the temp must count that file as
    # failed and move on — never abort the batch (module invariant)
    src, out = _setup(tmp_path, monkeypatch)
    real = develop_mod._reserve_temp
    calls = {"n": 0}

    def flaky(out_dir):
        calls["n"] += 1
        if calls["n"] <= 2:  # both attempts for the first raw
            raise OSError("disk full")
        return real(out_dir)

    monkeypatch.setattr(develop_mod, "_reserve_temp", flaky)
    stats = develop_mod.develop(src, out, denoise=False)
    assert stats == {"rendered": 1, "skipped": 0, "failed": 1, "total": 2}
    assert os.listdir(out) == ["IMG1.jpg"]


def test_failed_file_leaves_no_partial_output(tmp_path, monkeypatch):
    src, out = _setup(tmp_path, monkeypatch, n_raws=1)

    def boom(raw, jpg):
        raise OSError("exiftool exploded")

    monkeypatch.setattr(meta, "copy_metadata", boom)
    stats = develop_mod.develop(src, out, denoise=False)
    assert stats["failed"] == 1 and stats["rendered"] == 0
    # neither a final JPEG nor a stray temp file: the raw stays retryable
    assert os.listdir(out) == []
