"""Windows Defender Firewall rule helper using standard UAC elevation (no global firewall disable)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def add_firewall_rules(role: str, tcp_port: int = 9000, udp_port: int = 9001) -> dict[str, object]:
    """Prompt UAC once to add scoped ExamNet Windows Firewall rules for Teacher or Student."""
    if sys.platform != "win32":
        return {"ok": False, "message": "Windows Firewall helper is only supported on Windows."}

    exe_path = str(Path(sys.executable).resolve())
    if role == "teacher":
        cmds = [
            f'netsh advfirewall firewall delete rule name="ExamNet Teacher TCP {tcp_port}" >nul 2>&1',
            f'netsh advfirewall firewall delete rule name="ExamNet Teacher UDP {udp_port}" >nul 2>&1',
            f'netsh advfirewall firewall add rule name="ExamNet Teacher TCP {tcp_port}" dir=in action=allow protocol=TCP localport={tcp_port} profile=any',
            f'netsh advfirewall firewall add rule name="ExamNet Teacher UDP {udp_port}" dir=in action=allow protocol=UDP localport={udp_port} profile=any',
            f'netsh advfirewall firewall add rule name="ExamNet Teacher App" dir=in action=allow program="{exe_path}" profile=any',
        ]
    else:
        cmds = [
            'netsh advfirewall firewall delete rule name="ExamNet Student App In" >nul 2>&1',
            'netsh advfirewall firewall delete rule name="ExamNet Student App Out" >nul 2>&1',
            f'netsh advfirewall firewall add rule name="ExamNet Student App In" dir=in action=allow program="{exe_path}" profile=any',
            f'netsh advfirewall firewall add rule name="ExamNet Student App Out" dir=out action=allow program="{exe_path}" profile=any',
            f'netsh advfirewall firewall add rule name="ExamNet Student TCP {tcp_port}" dir=out action=allow protocol=TCP remoteport={tcp_port} profile=any',
            f'netsh advfirewall firewall add rule name="ExamNet Student UDP {udp_port}" dir=in action=allow protocol=UDP localport={udp_port} profile=any',
        ]

    joined = " & ".join(cmds)
    ps_cmd = (
        f'Start-Process -FilePath "cmd.exe" -Verb RunAs -Wait '
        f'-WindowStyle Hidden -ArgumentList "/c {joined}"'
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if proc.returncode == 0:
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
