"""dt.render error surfacing, using a fake darktable-cli shell script."""

import pytest

from rafinery import dt


def test_explicit_non_executable_path_is_actionable(tmp_path):
    plain = tmp_path / "not-a-binary"
    plain.write_text("just text")
    with pytest.raises(RuntimeError, match="not an executable file"):
        dt.resolve_darktable(str(plain))


def test_explicit_missing_path_is_actionable(tmp_path):
    with pytest.raises(RuntimeError, match="does not exist"):
        dt.resolve_darktable(str(tmp_path / "nope"))


def test_env_var_non_executable_is_actionable(tmp_path, monkeypatch):
    plain = tmp_path / "not-a-binary"
    plain.write_text("just text")
    monkeypatch.setenv("RAFINERY_DARKTABLE", str(plain))
    with pytest.raises(RuntimeError, match="RAFINERY_DARKTABLE"):
        dt.resolve_darktable()


def test_render_wraps_oserror(tmp_path):
    plain = tmp_path / "not-a-binary"
    plain.write_text("just text")  # exists but not executable -> OSError
    with pytest.raises(RuntimeError, match="could not run darktable-cli"):
        dt.render(
            str(plain),
            str(tmp_path / "IMG.RAF"),
            str(tmp_path / "o.png"),
            str(tmp_path),
        )


def test_render_surfaces_stderr_tail(tmp_path):
    fake = tmp_path / "fake-darktable-cli"
    fake.write_text(
        "#!/bin/sh\n"
        "echo 'harmless chatter' >&2\n"
        "echo 'cannot open RAF file' >&2\n"
        "exit 3\n"
    )
    fake.chmod(0o755)
    with pytest.raises(RuntimeError) as exc:
        dt.render(
            str(fake), str(tmp_path / "IMG.RAF"), str(tmp_path / "o.png"), str(tmp_path)
        )
    msg = str(exc.value)
    assert "cannot open RAF file" in msg and "exit 3" in msg and "IMG.RAF" in msg
