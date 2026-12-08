# Path: tests/test_rcon_client.py
# Purpose: Protect request/response correlation in the shared Factorio RCON client.

import socket
import struct
import threading
from unittest.mock import Mock

import pytest

from tools.rcon_client import (
    RconClient,
    RconError,
    SERVERDATA_EXECCOMMAND,
    SERVERDATA_RESPONSE_VALUE,
    _RESPONSE_BARRIER,
    _RESPONSE_MARKER,
)


def _client_with_packets(*packets: tuple[int, int, str], start_id: int = 42) -> RconClient:
    client = RconClient.__new__(RconClient)
    client._next_id = start_id
    client._sock = Mock(family=socket.AF_INET)
    client._recv_raw_packet = Mock(side_effect=[(i, kind, body.encode()) for i, kind, body in packets])
    return client


def test_command_skips_delayed_response_from_prior_request() -> None:
    """The 2026-09-08 run handed this mall record to find_line as its reply."""
    stale_loan = (
        "mall-bootstrap:v4:copper-cable:splitter:3:3:left:splitter:3:70:3:3:-"
        "|39.5|38.5|assembling-machine-1,splitter|assembling-machine-1,copper-cable"
    )
    client = _client_with_packets(
        (41, SERVERDATA_RESPONSE_VALUE, stale_loan),
        (42, SERVERDATA_RESPONSE_VALUE, "2 1 36.5:38.5,42.5:38.5 7"),
        (43, SERVERDATA_RESPONSE_VALUE, _RESPONSE_MARKER),
    )

    response = client.command("/sc rcon.print('line survey')")

    assert response == "2 1 36.5:38.5,42.5:38.5 7"
    assert client._recv_raw_packet.call_count == 3


def test_command_rejects_wrong_packet_type_for_matching_request() -> None:
    client = _client_with_packets((42, 99, "not a command response"))

    with pytest.raises(RconError, match="response type 99.*request 42"):
        client.command("/sc rcon.print('line survey')")


def test_command_reassembles_fragmented_multipacket_response() -> None:
    part1 = "A" * 4086
    part2 = "B" * 4086
    part3 = '{"ok":true,"tail":123}'
    client = _client_with_packets(
        (41, SERVERDATA_RESPONSE_VALUE, "stale-chunk"),
        (42, SERVERDATA_RESPONSE_VALUE, part1),
        (42, SERVERDATA_RESPONSE_VALUE, part2),
        (42, SERVERDATA_RESPONSE_VALUE, part3),
        (43, SERVERDATA_RESPONSE_VALUE, _RESPONSE_MARKER),
    )

    response = client.command("/research_bundle {}")

    assert response == part1 + part2 + part3
    client._sock.sendall.assert_called_once_with(
        _encode_packet(42, SERVERDATA_EXECCOMMAND, b"/research_bundle {}")
        + _encode_packet(43, SERVERDATA_EXECCOMMAND, _RESPONSE_BARRIER.encode())
    )
    if hasattr(socket, "TCP_QUICKACK"):
        assert client._sock.setsockopt.call_count == 3


def test_command_returns_empty_string_when_only_sentinel_arrives() -> None:
    client = _client_with_packets((43, SERVERDATA_RESPONSE_VALUE, _RESPONSE_MARKER))

    assert client.command("/server-save") == ""


def test_command_rejects_wrong_packet_type_on_sentinel() -> None:
    client = _client_with_packets(
        (42, SERVERDATA_RESPONSE_VALUE, "ok"),
        (43, 99, ""),
    )

    with pytest.raises(RconError, match="response type 99.*request 43"):
        client.command("/ping")


def _encode_packet(packet_id: int, packet_type: int, payload: bytes) -> bytes:
    body = struct.pack("<ii", packet_id, packet_type) + payload + b"\x00\x00"
    return struct.pack("<i", len(body)) + body


def _read_packet_from_sock(sock: socket.socket) -> tuple[int, int, bytes]:
    header = b""
    while len(header) < 4:
        header += sock.recv(4 - len(header))
    (size,) = struct.unpack("<i", header)
    data = b""
    while len(data) < size:
        data += sock.recv(size - len(data))
    packet_id, packet_type = struct.unpack("<ii", data[:8])
    return packet_id, packet_type, data[8:-2]


def test_socketpair_multipacket_preserves_split_utf8_and_large_payload() -> None:
    client_sock, server_sock = socket.socketpair()
    client = RconClient.__new__(RconClient)
    client._sock = client_sock
    client._next_id = 10

    # Place a 3-byte UTF-8 sequence ('—') straddling a 4086-byte boundary.
    large_payload = ("x" * 4085 + "—≥≤" + "y" * 12000).encode("utf-8")

    def serve() -> None:
        try:
            # 1st command: large fragmented response
            cmd_id, cmd_type, _ = _read_packet_from_sock(server_sock)
            sent_id, sent_type, marker = _read_packet_from_sock(server_sock)
            assert cmd_type == SERVERDATA_EXECCOMMAND
            assert sent_type == SERVERDATA_EXECCOMMAND
            assert marker == _RESPONSE_BARRIER.encode()
            for offset in range(0, len(large_payload), 4086):
                server_sock.sendall(
                    _encode_packet(cmd_id, SERVERDATA_RESPONSE_VALUE, large_payload[offset:offset + 4086])
                )
            server_sock.sendall(_encode_packet(sent_id, SERVERDATA_RESPONSE_VALUE, _RESPONSE_MARKER.encode()))

            # 2nd command: small single-packet fast path
            cmd2_id, _, _ = _read_packet_from_sock(server_sock)
            sent2_id, _, _ = _read_packet_from_sock(server_sock)
            server_sock.sendall(_encode_packet(cmd2_id, SERVERDATA_RESPONSE_VALUE, b'{"ok":true}'))
            server_sock.sendall(_encode_packet(sent2_id, SERVERDATA_RESPONSE_VALUE, _RESPONSE_MARKER.encode()))
        finally:
            server_sock.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        assert client.command("/big") == large_payload.decode("utf-8")
        assert client.command("/small") == '{"ok":true}'
    finally:
        client.close()
        thread.join(timeout=2.0)
