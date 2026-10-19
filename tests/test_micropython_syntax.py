"""Compiles every firmware file with the real MicroPython compiler (mpy-cross).

CPython accepts some code that MicroPython does not, so passing the other tests is not enough.
"""
import glob
import os
import subprocess
import sys

import pytest

mpy_cross = pytest.importorskip("mpy_cross")

FIRMWARE = os.path.join(os.path.dirname(__file__), "..", "firmware")
FILES = sorted(glob.glob(os.path.join(FIRMWARE, "*.py")) + glob.glob(os.path.join(FIRMWARE, "..", "tools", "uid_reader.py")))


def test_there_are_files_to_check():
    assert len(FILES) == 8


@pytest.mark.parametrize("path", FILES, ids=os.path.basename)
def test_compiles_with_micropython(path, tmp_path):
    out = tmp_path / "out.mpy"
    result = subprocess.run([sys.executable, "-m", "mpy_cross", "-o", str(out), path],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert out.stat().st_size > 0


def test_the_dashboard_has_no_external_resources():
    html = open(os.path.join(FIRMWARE, "www", "index.html"), encoding="utf-8").read()
    for bad in ("http://", "https://", "//cdn", "innerHTML"):
        assert bad not in html, bad
