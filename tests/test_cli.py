import re
from pathlib import Path

import pytest

from sift import __version__
from sift.cli import main

PYPROJECT = Path(__file__).parent.parent / "pyproject.toml"


def test_version_comes_from_pyproject(capsys: pytest.CaptureFixture[str]) -> None:
    match = re.search(r'^version = "([^"]+)"$', PYPROJECT.read_text(), re.MULTILINE)
    assert match, "pyproject.toml should set a static version"
    assert __version__ == match.group(1)

    with pytest.raises(SystemExit) as exit_info:
        main(["-V"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == f"sift {__version__}"
