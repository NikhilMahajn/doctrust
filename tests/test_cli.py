"""Tests for the DocTrust version CLI."""

from __future__ import annotations

import subprocess
import sys

from doctrust import __version__
from doctrust.cli import main


def test_cli_prints_version_without_arguments(capsys) -> None:
    assert main([]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == f"DocTrust {__version__}"
    assert captured.err == ""


def test_cli_prints_version_with_version_flag(capsys) -> None:
    assert main(["--version"]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == f"DocTrust {__version__}"
    assert captured.err == ""


def test_python_module_entry_point_prints_version() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "doctrust"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert result.stdout.strip() == f"DocTrust {__version__}"
