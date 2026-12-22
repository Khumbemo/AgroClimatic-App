"""Static checks of the Windows one-click scripts (update.bat / update.ps1 / start.bat)."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("name", ["update.bat", "update.ps1", "start.bat"])
def test_scripts_are_ascii_with_windows_line_endings(name):
    raw = (ROOT / name).read_bytes()
    raw.decode("ascii")  # Windows PowerShell 5.1 reads BOM-less files as the ANSI code page
    assert b"\n" in raw and raw.count(b"\r\n") == raw.count(b"\n")


def test_update_bat_is_a_single_line():
    # cmd reads a running .bat line by line, and update.ps1 replaces update.bat while it runs.
    lines = (ROOT / "update.bat").read_bytes().decode().splitlines()
    assert len(lines) == 1 and "update.ps1" in lines[0] and lines[0].rstrip().endswith("exit /b")


def test_update_never_deletes_and_keeps_data_and_secrets():
    text = (ROOT / "update.ps1").read_text()
    robocopy = next(line for line in text.splitlines() if line.lstrip().startswith("& robocopy"))
    assert "/E " in robocopy and "/MIR" not in robocopy and "/PURGE" not in robocopy
    assert "(Join-Path $App 'data')" in robocopy and "secrets.toml" in robocopy
    assert "AgroClimatic-backups" in text  # data backed up before copying
    assert "Test-Path -LiteralPath (Join-Path $App 'app.py')" in text  # only runs inside the app folder


def test_zip_link_points_at_the_default_branch():
    text = (ROOT / "update.ps1").read_text()
    assert "archive/refs/heads/feature/scientific-nursery-app-11984729286802869741.zip" in text


@pytest.mark.skipif(shutil.which("pwsh") is None, reason="PowerShell not installed")
def test_update_ps1_parses():
    script = (
        "$e = $null; [System.Management.Automation.Language.Parser]::ParseFile("
        f"'{ROOT / 'update.ps1'}', [ref]$null, [ref]$e) | Out-Null; $e.Count"
    )
    out = subprocess.run(["pwsh", "-NoProfile", "-c", script], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "0"
