"""Preview validation and cleanup tests. darktable is faked or never reached."""

import os
import tempfile

import pytest

from rafinery import dt, preview


def test_unknown_level_is_actionable(tmp_path):
    with pytest.raises(ValueError, match="unknown level"):
        preview.build_preview(
            str(tmp_path), str(tmp_path / "o.jpg"), levels=("punchy", "bogus")
        )


def test_nonpositive_n_is_actionable(tmp_path):
    with pytest.raises(ValueError, match="n must be at least 1"):
        preview.build_preview(str(tmp_path), str(tmp_path / "o.jpg"), n=0)


def test_failed_preview_cleans_config_dir(tmp_path, monkeypatch):
    (tmp_path / "a.RAF").write_bytes(b"raw")
    monkeypatch.setattr(dt, "resolve_darktable", lambda p=None: "darktable-cli")

    def boom(*args, **kwargs):
        raise RuntimeError("render failed")

    monkeypatch.setattr(dt, "render", boom)

    created = []
    real_mkdtemp = tempfile.mkdtemp

    def recording_mkdtemp(*args, **kwargs):
        d = real_mkdtemp(*args, **kwargs)
        created.append(d)
        return d

    monkeypatch.setattr(tempfile, "mkdtemp", recording_mkdtemp)
    with pytest.raises(RuntimeError, match="render failed"):
        preview.build_preview(str(tmp_path), str(tmp_path / "o.jpg"), n=1)
    assert created and not any(os.path.exists(d) for d in created)
