"""Tests for Windows Firewall helper quoting, path verification, and startup caching."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

from examnet_shared import firewall


def test_build_netsh_commands_handles_spaces_in_exe_path() -> None:
    exe = r"C:\Users\Test User\AppData\Local\Programs\ExamNet Student\examnet-student-agent.exe"
    cmds = firewall._build_netsh_commands("student", exe, 9000, 9001)
    assert any(f'program="{exe}"' in c and "dir=in" in c for c in cmds)
    assert any(f'program="{exe}"' in c and "dir=out" in c for c in cmds)
    assert any("localport=9001" in c and "protocol=UDP" in c for c in cmds)

    t_cmds = firewall._build_netsh_commands("teacher", exe, 9000, 9001)
    assert any("localport=9000" in c and "protocol=TCP" in c for c in t_cmds)
    assert any(f'program="{exe}"' in c for c in t_cmds)


def test_ensure_firewall_rules_on_startup_caches_exe_path(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    fake_exe = str(Path(sys.executable).resolve())

    with (
        patch.object(firewall, "_rules_verified", return_value=False) as mock_ver,
        patch.object(firewall, "add_firewall_rules", return_value={"ok": True, "message": "added"}) as mock_add,
    ):
        res1 = firewall.ensure_firewall_rules_on_startup("student", 9000, 9001)
        assert res1["ok"] is True
        mock_add.assert_called_once_with("student", tcp_port=9000, udp_port=9001)
        marker = tmp_path / "ExamNet" / "student" / ".firewall_checked"
        assert marker.exists()
        assert marker.read_text(encoding="utf-8") == fake_exe

    # Subsequent run with matching exe_path and verified rule skips add_firewall_rules
    with (
        patch.object(firewall, "_rules_verified", return_value=True),
        patch.object(firewall, "add_firewall_rules") as mock_add2,
    ):
        res2 = firewall.ensure_firewall_rules_on_startup("student", 9000, 9001)
        assert res2.get("skipped") is True
        assert res2.get("reason") == "cached"
        mock_add2.assert_not_called()
