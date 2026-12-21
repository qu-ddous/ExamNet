"""Tests for exact 10-byte zfill(10) framing, fragmented TCP reads, UTF-8, and malformed inputs."""

from __future__ import annotations

import json
import socket
import threading

import pytest

from examnet_shared.errors import ErrorCode, ProtocolFramingError
from examnet_shared.framing import encode_frame, recv_frame, send_frame


def _socket_pair():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    cli = socket.create_connection(("127.0.0.1", port), timeout=5.0)
    conn, _ = srv.accept()
    conn.settimeout(5.0)
    srv.close()
    return cli, conn


def test_encode_frame_uses_exact_10_byte_utf8_byte_length():
    msg = {"type": "REGISTER", "payload": {"name": "Ayesha — احمد", "roll_number": "CS-01"}}
    frame = encode_frame(msg)
    header = frame[:10].decode("ascii")
    payload = frame[10:]
    assert len(header) == 10
    assert header.isdigit()
    assert int(header) == len(payload)
    # Multi-byte UTF-8 characters mean byte length > char length
    assert len(payload) > len(payload.decode("utf-8"))


def test_fragmented_header_and_payload_reads():
    cli, conn = _socket_pair()
    try:
        msg1 = {"protocol_version": 1, "type": "REGISTER", "payload": {"name": "Ali", "roll": "101"}}
        msg2 = {"protocol_version": 1, "type": "HEARTBEAT", "payload": {"seq": 2}}
        raw = encode_frame(msg1) + encode_frame(msg2)

        def trickle():
            # Send 1 byte at a time for first 15 bytes, then chunks
            for i in range(0, len(raw), 3):
                cli.sendall(raw[i : i + 3])

        t = threading.Thread(target=trickle, daemon=True)
        t.start()

        r1 = recv_frame(conn)
        r2 = recv_frame(conn)
        t.join(timeout=2.0)
        assert r1 == msg1
        assert r2 == msg2
    finally:
        cli.close()
        conn.close()


def test_rejects_invalid_header_zero_length_and_oversized():
    cli, conn = _socket_pair()
    try:
        cli.sendall(b"00000abcde{}")
        with pytest.raises(ProtocolFramingError):
            recv_frame(conn)
    finally:
        cli.close()
        conn.close()

    cli, conn = _socket_pair()
    try:
        cli.sendall(b"0000000000")
        with pytest.raises(ProtocolFramingError):
            recv_frame(conn)
    finally:
        cli.close()
        conn.close()

    cli, conn = _socket_pair()
    try:
        cli.sendall(b"0005000000")
        with pytest.raises(ProtocolFramingError) as exc:
            recv_frame(conn, max_payload_bytes=1024)
        assert exc.value.code == ErrorCode.PAYLOAD_TOO_LARGE
    finally:
        cli.close()
        conn.close()


def test_rejects_invalid_utf8_and_malformed_json():
    cli, conn = _socket_pair()
    try:
        bad = b"\xff\xfe\xfd"
        cli.sendall(str(len(bad)).zfill(10).encode("ascii") + bad)
        with pytest.raises(ProtocolFramingError):
            recv_frame(conn)
    finally:
        cli.close()
        conn.close()

    cli, conn = _socket_pair()
    try:
        bad_json = b"{not-json"
        cli.sendall(str(len(bad_json)).zfill(10).encode("ascii") + bad_json)
        with pytest.raises(ProtocolFramingError):
            recv_frame(conn)
    finally:
        cli.close()
        conn.close()
