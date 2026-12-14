"""Tests for the tinyrouter command line. Implements R10.1; follows TD-005 (accessibility)."""

import os
import subprocess
import sys

import pytest

from tinyrouter import __version__
from tinyrouter.cli import main

ANSI_ESCAPE = "\x1b["


def test_r10_1_version_prints_package_version(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = main(["--version"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert out.strip() == f"tinyrouter {__version__}"


def test_forced_color_emits_ansi(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Proves the no-color tests below are meaningful: without them, color does appear.
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("FORCE_COLOR", "1")
    main(["--version"])
    assert ANSI_ESCAPE in capsys.readouterr().out


def test_no_color_env_strips_ansi(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("FORCE_COLOR", "1")  # NO_COLOR must still win
    main(["--version"])
    assert ANSI_ESCAPE not in capsys.readouterr().out


def test_no_color_flag_strips_ansi(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("FORCE_COLOR", "1")  # --no-color must still win
    main(["--no-color", "--version"])
    assert ANSI_ESCAPE not in capsys.readouterr().out


def test_piped_output_is_plain(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    main(["--version"])  # capsys output is not a terminal
    assert ANSI_ESCAPE not in capsys.readouterr().out


def test_no_args_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = main([])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "usage:" in out.lower()
    assert "--version" in out


def test_unknown_flag_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--definitely-not-a-flag"])
    assert exc.value.code == 2
    assert "usage:" in capsys.readouterr().err.lower()


def test_r10_1_module_entry_point() -> None:
    env = {**os.environ, "NO_COLOR": "1"}
    result = subprocess.run(
        [sys.executable, "-m", "tinyrouter", "--version"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == f"tinyrouter {__version__}"
