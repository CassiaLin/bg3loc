"""Player-mode installer: file encodings that Windows tools depend on."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_batch_launcher_is_ascii_and_calls_installer():
    data = (ROOT / "Install_TW_Mod.bat").read_bytes()
    data.decode("ascii")  # cmd.exe mis-parses non-ASCII batch files
    assert b"player\\install_mod.ps1" in data


def test_installer_script_has_utf8_bom():
    # Windows PowerShell 5.1 reads BOM-less scripts as ANSI and garbles Chinese.
    data = (ROOT / "player" / "install_mod.ps1").read_bytes()
    assert data.startswith(b"\xef\xbb\xbf")
    text = data[3:].decode("utf-8")
    assert "BG3LocRetranslation.pak" in text and "mod-v" in text
