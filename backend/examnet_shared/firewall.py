"""Windows Defender Firewall rule helper using standard UAC elevation (no global firewall disable)."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import tempfile
from pathlib import Path

_log = logging.getLogger("examnet.firewall")


def _build_netsh_commands(role: str, exe_path: str, tcp_port: int, udp_port: int) -> list[str]:
    """Build idempotent netsh advfirewall commands for Teacher or Student."""
    if role == "teacher":
        return [
            f'netsh advfirewall firewall delete rule name="ExamNet Teacher TCP {tcp_port}" >nul 2>&1',
            f'netsh advfirewall firewall delete rule name="ExamNet Teacher UDP {udp_port}" >nul 2>&1',
            'netsh advfirewall firewall delete rule name="ExamNet Teacher App" >nul 2>&1',
            f'netsh advfirewall firewall add rule name="ExamNet Teacher TCP {tcp_port}" dir=in action=allow protocol=TCP localport={tcp_port} profile=any',
            f'netsh advfirewall firewall add rule name="ExamNet Teacher UDP {udp_port}" dir=in action=allow protocol=UDP localport={udp_port} profile=any',
            f'netsh advfirewall firewall add rule name="ExamNet Teacher App" dir=in action=allow program="{exe_path}" profile=any',
        ]
    return [
        'netsh advfirewall firewall delete rule name="ExamNet Student App In" >nul 2>&1',
        'netsh advfirewall firewall delete rule name="ExamNet Student App Out" >nul 2>&1',
        f'netsh advfirewall firewall delete rule name="ExamNet Student TCP {tcp_port}" >nul 2>&1',
        f'netsh advfirewall firewall delete rule name="ExamNet Student UDP {udp_port}" >nul 2>&1',
        f'netsh advfirewall firewall add rule name="ExamNet Student App In" dir=in action=allow program="{exe_path}" profile=any',
        f'netsh advfirewall firewall add rule name="ExamNet Student App Out" dir=out action=allow program="{exe_path}" profile=any',
        f'netsh advfirewall firewall add rule name="ExamNet Student TCP {tcp_port}" dir=out action=allow protocol=TCP remoteport={tcp_port} profile=any',
        f'netsh advfirewall firewall add rule name="ExamNet Student UDP {udp_port}" dir=in action=allow protocol=UDP localport={udp_port} profile=any',
    ]


def add_firewall_rules(role: str, tcp_port: int = 9000, udp_port: int = 9001) -> dict[str, object]:
    """Prompt UAC once to add scoped ExamNet Windows Firewall rules for Teacher or Student."""
    if sys.platform != "win32":
        return {"ok": False, "message": "Windows Firewall helper is only supported on Windows."}

    exe_path = str(Path(sys.executable).resolve())
    cmds = _build_netsh_commands(role, exe_path, tcp_port, udp_port)
    check_name = f"ExamNet Teacher TCP {tcp_port}" if role == "teacher" else "ExamNet Student App In"

    bat_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".cmd",
            prefix=f"examnet_fw_{role}_",
            delete=False,
            encoding="utf-8",
        ) as tmp:
            tmp.write("@echo off\r\n")
            for cmd in cmds:
                tmp.write(f"{cmd}\r\n")
            bat_path = Path(tmp.name)

        escaped_bat = str(bat_path).replace("'", "''")
        ps_cmd = (
            f"Start-Process -FilePath 'cmd.exe' -Verb RunAs -Wait "
            f"-WindowStyle Hidden -ArgumentList '/c', '\"{escaped_bat}\"'"
        )
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if proc.returncode == 0 and _rules_verified(role, exe_path, tcp_port):
            return {
                "ok": True,
                "message": f"Windows Firewall rules added for ExamNet {role.title()} (TCP {tcp_port}, UDP {udp_port}).",
            }
        return {
            "ok": False,
            "message": proc.stderr.strip() or "Firewall rule prompt was cancelled or denied.",
        }
    except Exception as exc:
        return {"ok": False, "message": str(exc)}
    finally:
        if bat_path is not None:
            try:
                bat_path.unlink(missing_ok=True)
            except OSError:
                pass


def firewall_rule_exists(rule_name: str, expected_program: str | None = None) -> bool:
    """Check silently without UAC whether a named Windows Firewall rule already exists."""
    if sys.platform != "win32":
        return True
    try:
        proc = subprocess.run(
            ["netsh", "advfirewall", "firewall", "show", "rule", f"name={rule_name}", "verbose"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if proc.returncode != 0:
            return False
        if expected_program:
            return expected_program.lower() in proc.stdout.lower()
        return True
    except Exception:
        return False


def _rules_verified(role: str, exe_path: str, tcp_port: int) -> bool:
    """Verify both port and program-scoped firewall rules exist for the current executable."""
    if role == "teacher":
        return firewall_rule_exists(f"ExamNet Teacher TCP {tcp_port}") and firewall_rule_exists(
            "ExamNet Teacher App", expected_program=exe_path
        )
    return firewall_rule_exists("ExamNet Student App In", expected_program=exe_path)


def ensure_firewall_rules_on_startup(role: str, tcp_port: int = 9000, udp_port: int = 9001) -> dict[str, object]:
    """Automatically prompt UAC once on first packaged launch if ExamNet firewall rules are missing."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return {"ok": True, "skipped": True, "reason": "non-frozen-or-non-win32"}

    exe_path = str(Path(sys.executable).resolve())
    marker_dir = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "ExamNet" / role
    marker_file = marker_dir / ".firewall_checked"

    if marker_file.exists():
        try:
            cached = marker_file.read_text(encoding="utf-8").strip()
            if cached == exe_path and _rules_verified(role, exe_path, tcp_port):
                return {"ok": True, "skipped": True, "reason": "cached"}
        except OSError:
            pass

    if not _rules_verified(role, exe_path, tcp_port):
        res = add_firewall_rules(role, tcp_port=tcp_port, udp_port=udp_port)
        if res.get("ok"):
            marker_dir.mkdir(parents=True, exist_ok=True)
            marker_file.write_text(exe_path, encoding="utf-8")
            _log.info("Firewall rules verified/added for %s: %s", role, res.get("message"))
        else:
            _log.warning("Firewall rules not added for %s: %s", role, res.get("message"))
        return res

    marker_dir.mkdir(parents=True, exist_ok=True)
    marker_file.write_text(exe_path, encoding="utf-8")
    return {"ok": True, "skipped": True, "reason": "rule-already-present"}
