"""Exact 10-byte ASCII zero-filled TCP framing for UTF-8 JSON messages."""

from __future__ import annotations

import json
import socket
from typing import Any

from examnet_shared import DEFAULT_MAX_PAYLOAD_BYTES, HEADER_LENGTH
from examnet_shared.errors import ErrorCode, ProtocolFramingError


def encode_frame(message: dict[str, Any], max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES) -> bytes:
    """Serialize a dict to UTF-8 JSON prefixed with a 10-byte ASCII zfill(10) byte length."""
    payload = json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(payload) == 0:
        raise ProtocolFramingError("Payload cannot be empty")
    if len(payload) > max_payload_bytes:
        raise ProtocolFramingError(
            f"Payload size {len(payload)} exceeds max {max_payload_bytes}",
            code=ErrorCode.PAYLOAD_TOO_LARGE,
        )
    header = str(len(payload)).zfill(HEADER_LENGTH).encode("ascii")
    if len(header) != HEADER_LENGTH:
        raise ProtocolFramingError("Header length overflow", code=ErrorCode.PAYLOAD_TOO_LARGE)
    return header + payload


def recv_exact(sock: socket.socket, num_bytes: int) -> bytes:
    """Read exactly num_bytes from a TCP stream, handling fragmented deliveries."""
    chunks: list[bytes] = []
    remaining = num_bytes
    while remaining > 0:
        chunk = sock.recv(remaining)
        if not chunk:
            raise ConnectionError("Peer closed connection during recv_exact")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def send_frame(
    sock: socket.socket,
    message: dict[str, Any],
    max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES,
) -> None:
    """Encode and send a complete framed message over a TCP socket."""
    frame = encode_frame(message, max_payload_bytes=max_payload_bytes)
    sock.sendall(frame)


def recv_frame(
    sock: socket.socket,
    max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES,
) -> dict[str, Any]:
    """Read one framed UTF-8 JSON message from a TCP socket."""
    header_bytes = recv_exact(sock, HEADER_LENGTH)
    try:
        header_str = header_bytes.decode("ascii")
    except UnicodeDecodeError as exc:
        raise ProtocolFramingError("Header is not valid ASCII") from exc

    if not header_str.isdigit():
        raise ProtocolFramingError(f"Header must be 10 ASCII digits, got {header_str!r}")

    payload_length = int(header_str)
    if payload_length <= 0:
        raise ProtocolFramingError("Payload length must be greater than zero")
    if payload_length > max_payload_bytes:
        raise ProtocolFramingError(
            f"Payload length {payload_length} exceeds max {max_payload_bytes}",
            code=ErrorCode.PAYLOAD_TOO_LARGE,
        )

    payload_bytes = recv_exact(sock, payload_length)
    try:
        payload_text = payload_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ProtocolFramingError("Payload is not valid UTF-8") from exc

    try:
        data = json.loads(payload_text)
    except json.JSONDecodeError as exc:
        raise ProtocolFramingError(f"Malformed JSON payload: {exc.msg}") from exc

    if not isinstance(data, dict):
        raise ProtocolFramingError("Top-level JSON payload must be an object")

    return data
