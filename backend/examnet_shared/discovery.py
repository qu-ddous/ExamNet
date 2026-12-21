"""Optional UDP LAN discovery responder and scanner (discovery only, no exam data)."""

from __future__ import annotations

import json
import socket
import threading
from dataclasses import dataclass
from typing import Callable

from examnet_shared import DEFAULT_UDP_DISCOVERY_PORT, PROTOCOL_VERSION

DISCOVERY_MAGIC = "EXAMNET_DISCOVER_V1"


@dataclass(frozen=True)
class DiscoveredHost:
    host_ip: str
    tcp_port: int
    server_name: str
    exam_title: str | None
    exam_status: str | None
    protocol_version: int


def get_local_lan_ips() -> list[dict[str, str]]:
    """Return non-loopback IPv4 addresses detected on this machine."""
    results: list[dict[str, str]] = []
    seen: set[str] = set()
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, family=socket.AF_INET):
            ip = str(info[4][0])
            if not ip.startswith("127.") and ip not in seen:
                seen.add(ip)
                results.append({"ip": ip, "interface": hostname})
    except OSError:
        pass

    # Fallback probe using UDP connect (no packets sent)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
            if not ip.startswith("127.") and ip not in seen:
                seen.add(ip)
                results.append({"ip": ip, "interface": "Primary LAN"})
    except OSError:
        pass

    if not results:
        results.append({"ip": "127.0.0.1", "interface": "Loopback"})
    return results


class UdpDiscoveryResponder:
    """Listens for UDP broadcast probes and replies with Teacher TCP host/port metadata."""

    def __init__(
        self,
        udp_port: int = DEFAULT_UDP_DISCOVERY_PORT,
        tcp_port: int = 9000,
        status_provider: Callable[[], dict[str, str | None]] | None = None,
    ) -> None:
        self.udp_port = udp_port
        self.tcp_port = tcp_port
        self.status_provider = status_provider
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._sock: socket.socket | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.settimeout(0.5)
        sock.bind(("0.0.0.0", self.udp_port))
        self._sock = sock
        self._thread = threading.Thread(target=self._run, name="UdpDiscoveryResponder", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        assert self._sock is not None
        while not self._stop_event.is_set():
            try:
                data, addr = self._sock.recvfrom(1024)
            except socket.timeout:
                continue
            except OSError:
                break

            if data.decode("utf-8", errors="ignore").strip() != DISCOVERY_MAGIC:
                continue

            meta = self.status_provider() if self.status_provider else {}
            reply = {
                "service": "ExamNet",
                "protocol_version": PROTOCOL_VERSION,
                "tcp_port": self.tcp_port,
                "server_name": socket.gethostname(),
                "exam_title": meta.get("exam_title"),
                "exam_status": meta.get("exam_status"),
            }
            try:
                self._sock.sendto(json.dumps(reply).encode("utf-8"), addr)
            except OSError:
                pass

    def stop(self) -> None:
        self._stop_event.set()
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None


def discover_teacher_hosts(
    udp_port: int = DEFAULT_UDP_DISCOVERY_PORT,
    timeout_seconds: float = 1.5,
) -> list[DiscoveredHost]:
    """Broadcast a discovery probe on the local LAN and collect responding Teacher hosts."""
    hosts: dict[tuple[str, int], DiscoveredHost] = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(0.3)
        probe = DISCOVERY_MAGIC.encode("utf-8")
        targets = [("255.255.255.255", udp_port), ("127.0.0.1", udp_port)]
        for target in targets:
            try:
                sock.sendto(probe, target)
            except OSError:
                pass

        import time

        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            try:
                data, addr = sock.recvfrom(2048)
                payload = json.loads(data.decode("utf-8"))
                if payload.get("service") == "ExamNet":
                    tcp_port = int(payload["tcp_port"])
                    key = (addr[0], tcp_port)
                    hosts[key] = DiscoveredHost(
                        host_ip=addr[0],
                        tcp_port=tcp_port,
                        server_name=str(payload.get("server_name", addr[0])),
                        exam_title=payload.get("exam_title"),
                        exam_status=payload.get("exam_status"),
                        protocol_version=int(payload.get("protocol_version", PROTOCOL_VERSION)),
                    )
            except socket.timeout:
                continue
            except (OSError, ValueError, KeyError, json.JSONDecodeError):
                continue
    return list(hosts.values())
