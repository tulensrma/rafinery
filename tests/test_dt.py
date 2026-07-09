"""dt.render error surfacing, using a fake darktable-cli shell script."""

import pytest

from rafinery import dt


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
